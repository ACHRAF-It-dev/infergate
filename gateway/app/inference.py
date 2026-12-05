import asyncio
import time
from typing import Any
from uuid import UUID

import asyncpg
import httpx
from fastapi import HTTPException, status

from .config import settings
from .schemas import InferenceTelemetryOut, MessageCreate, MessageOut, ModelInfo, SendMessageResponse
from .security import CurrentUser

_status_cache_lock = asyncio.Lock()
_status_cache_expires: float = 0.0
_status_cache_data: list[ModelInfo] = []
MODEL_HEALTH_TTL_S = 5.0


async def _probe_model_health(
    http_client: httpx.AsyncClient,
    row: asyncpg.Record,
) -> ModelInfo:
    upstream_path = row["upstream_path"].strip("/")
    url = f"{settings.model_lb_url}/{upstream_path}/health"
    model_status = "down"
    try:
        resp = await http_client.get(url, timeout=2.0)
        if resp.status_code == 200:
            model_status = "ok"
        elif resp.status_code == 503:
            model_status = "loading"
    except httpx.HTTPError:
        model_status = "down"

    return ModelInfo(
        key=row["key"],
        display_name=row["display_name"],
        params_millions=int(row["params_millions"]),
        status=model_status,
    )


async def get_model_statuses(
    pool: asyncpg.Pool,
    http_client: httpx.AsyncClient,
) -> list[ModelInfo]:
    """Return active models with live worker health cached for 5 seconds."""
    global _status_cache_expires, _status_cache_data

    now = time.monotonic()
    if now < _status_cache_expires and _status_cache_data:
        return _status_cache_data

    async with _status_cache_lock:
        now = time.monotonic()
        if now < _status_cache_expires and _status_cache_data:
            return _status_cache_data

        rows = await pool.fetch(
            """
            SELECT key, display_name, params_millions, upstream_path
            FROM models
            WHERE is_active = TRUE
            ORDER BY params_millions ASC
            """
        )
        results = await asyncio.gather(
            *(_probe_model_health(http_client, row) for row in rows)
        )
        _status_cache_data = list(results)
        _status_cache_expires = time.monotonic() + MODEL_HEALTH_TTL_S
        return _status_cache_data


def _extract_worker_addr(headers: httpx.Headers) -> str | None:
    raw = headers.get("X-Upstream-Addr")
    if not raw:
        return None
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return parts[-1][:64] if parts else None


def _trim_history(rows: list[asyncpg.Record]) -> list[dict[str, str]]:
    """Convert descending DB message rows into chronological context within char budget."""
    chronological = list(reversed(rows))
    selected: list[dict[str, str]] = []
    total_chars = 0

    # Walk newest-to-oldest when counting budget, then reverse so oldest messages are dropped first.
    for row in reversed(chronological):
        content = row["content"]
        next_len = len(content)
        if selected and total_chars + next_len > settings.context_max_chars:
            break
        if not selected and next_len > settings.context_max_chars:
            content = content[-settings.context_max_chars :]
            next_len = len(content)
        selected.append({"role": row["role"], "content": content})
        total_chars += next_len

    selected.reverse()
    return selected


async def _log_failure(
    pool: asyncpg.Pool,
    *,
    user_id: int,
    session_id: UUID,
    model_key: str,
    worker_addr: str | None,
    log_status: str,
    http_status: int,
    gateway_latency_ms: int,
    error_text: str,
) -> None:
    await pool.execute(
        """
        INSERT INTO inference_logs (
          user_id, session_id, message_id, model_key, worker_addr,
          status, http_status, gateway_latency_ms, error
        )
        VALUES ($1, $2, NULL, $3, $4, $5, $6, $7, $8)
        """,
        user_id,
        session_id,
        model_key,
        worker_addr,
        log_status,
        http_status,
        gateway_latency_ms,
        error_text[:500],
    )


async def send_message(
    pool: asyncpg.Pool,
    http_client: httpx.AsyncClient,
    user: CurrentUser,
    session_id: UUID,
    req: MessageCreate,
) -> SendMessageResponse:
    """Stitch tenant-isolated history, run worker inference, and persist messages + telemetry."""
    t0 = time.monotonic()

    session_row = await pool.fetchrow(
        """
        SELECT s.id, s.model_key, s.title, m.upstream_path
        FROM chat_sessions s
        JOIN models m ON m.key = s.model_key
        WHERE s.id = $1 AND s.user_id = $2
        """,
        session_id,
        user.user_id,
    )
    if session_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        )

    model_key = session_row["model_key"]
    upstream_path = session_row["upstream_path"].strip("/")

    history_rows = await pool.fetch(
        """
        SELECT role, content
        FROM messages
        WHERE session_id = $1
        ORDER BY id DESC
        LIMIT $2
        """,
        session_id,
        settings.context_max_messages,
    )
    trimmed_history = _trim_history(history_rows)

    prompt_messages: list[dict[str, str]] = [
        {"role": "system", "content": settings.system_prompt},
        *trimmed_history,
        {"role": "user", "content": req.content},
    ]

    payload: dict[str, Any] = {
        "model": model_key,
        "messages": prompt_messages,
        "max_tokens": req.max_tokens,
        "temperature": req.temperature,
        "cache_prompt": True,
    }
    if req.seed is not None:
        payload["seed"] = req.seed

    worker_url = f"{settings.model_lb_url}/{upstream_path}/v1/chat/completions"
    worker_addr: str | None = None

    try:
        resp = await http_client.post(
            worker_url,
            json=payload,
            timeout=settings.worker_timeout_s,
        )
        worker_addr = _extract_worker_addr(resp.headers)
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        assistant_text = (choices[0]["message"]["content"] or "").strip()
        if not assistant_text:
            raise ValueError("Worker returned empty completion text")
    except httpx.TimeoutException as exc:
        latency_ms = round((time.monotonic() - t0) * 1000)
        await _log_failure(
            pool,
            user_id=user.user_id,
            session_id=session_id,
            model_key=model_key,
            worker_addr=worker_addr,
            log_status="timeout",
            http_status=status.HTTP_504_GATEWAY_TIMEOUT,
            gateway_latency_ms=latency_ms,
            error_text=f"Worker request timed out: {exc}",
        )
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Model worker timed out",
        ) from exc
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        latency_ms = round((time.monotonic() - t0) * 1000)
        upstream_code = (
            exc.response.status_code
            if isinstance(exc, httpx.HTTPStatusError)
            else status.HTTP_502_BAD_GATEWAY
        )
        await _log_failure(
            pool,
            user_id=user.user_id,
            session_id=session_id,
            model_key=model_key,
            worker_addr=worker_addr,
            log_status="error",
            http_status=upstream_code,
            gateway_latency_ms=latency_ms,
            error_text=f"Worker error: {exc}",
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Model worker failed to generate a response",
        ) from exc

    usage = data.get("usage") or {}
    timings = data.get("timings") or {}

    prompt_tokens = (
        int(usage["prompt_tokens"]) if usage.get("prompt_tokens") is not None else None
    )
    completion_tokens = (
        int(usage["completion_tokens"])
        if usage.get("completion_tokens") is not None
        else None
    )

    prompt_ms = timings.get("prompt_ms")
    predicted_ms = timings.get("predicted_ms")
    inference_ms: int | None = None
    if prompt_ms is not None or predicted_ms is not None:
        inference_ms = round(float(prompt_ms or 0.0) + float(predicted_ms or 0.0))

    raw_tps = timings.get("predicted_per_second")
    tokens_per_sec = round(float(raw_tps), 2) if raw_tps is not None else None

    gateway_latency_ms = round((time.monotonic() - t0) * 1000)
    auto_title = " ".join(req.content.split())[:40] or "New chat"

    async with pool.acquire() as conn:
        async with conn.transaction():
            user_msg_row = await conn.fetchrow(
                """
                INSERT INTO messages (session_id, role, content, model_key, token_count)
                VALUES ($1, 'user', $2, NULL, $3)
                RETURNING id, role, content, model_key, created_at
                """,
                session_id,
                req.content,
                prompt_tokens,
            )
            assistant_msg_row = await conn.fetchrow(
                """
                INSERT INTO messages (session_id, role, content, model_key, token_count)
                VALUES ($1, 'assistant', $2, $3, $4)
                RETURNING id, role, content, model_key, created_at
                """,
                session_id,
                assistant_text,
                model_key,
                completion_tokens,
            )
            await conn.execute(
                """
                UPDATE chat_sessions
                SET updated_at = now(),
                    title = CASE WHEN title = 'New chat' THEN $2 ELSE title END
                WHERE id = $1
                """,
                session_id,
                auto_title,
            )
            await conn.execute(
                """
                INSERT INTO inference_logs (
                  user_id, session_id, message_id, model_key, worker_addr,
                  status, http_status, prompt_tokens, completion_tokens,
                  gateway_latency_ms, inference_ms, tokens_per_sec
                )
                VALUES ($1, $2, $3, $4, $5, 'ok', 200, $6, $7, $8, $9, $10)
                """,
                user.user_id,
                session_id,
                assistant_msg_row["id"],
                model_key,
                worker_addr,
                prompt_tokens,
                completion_tokens,
                gateway_latency_ms,
                inference_ms,
                tokens_per_sec,
            )

    return SendMessageResponse(
        user_message=MessageOut(
            id=int(user_msg_row["id"]),
            role=user_msg_row["role"],
            content=user_msg_row["content"],
            model_key=user_msg_row["model_key"],
            created_at=user_msg_row["created_at"],
        ),
        assistant_message=MessageOut(
            id=int(assistant_msg_row["id"]),
            role=assistant_msg_row["role"],
            content=assistant_msg_row["content"],
            model_key=assistant_msg_row["model_key"],
            created_at=assistant_msg_row["created_at"],
        ),
        telemetry=InferenceTelemetryOut(
            model_key=model_key,
            worker_addr=worker_addr,
            gateway_latency_ms=gateway_latency_ms,
            inference_ms=inference_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tokens_per_sec=tokens_per_sec,
        ),
    )
