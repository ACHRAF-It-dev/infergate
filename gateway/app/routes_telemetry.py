from fastapi import APIRouter, Depends, Query

from .db import get_pool
from .schemas import TelemetryLogOut, TelemetrySummaryItem
from .security import CurrentUser, get_current_user

router = APIRouter(prefix="/api/telemetry", tags=["telemetry"])


@router.get("/recent", response_model=list[TelemetryLogOut])
async def get_recent_telemetry(
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
) -> list[TelemetryLogOut]:
    pool = get_pool()
    rows = await pool.fetch(
        """
        SELECT id, session_id, message_id, model_key, worker_addr,
               status, http_status, prompt_tokens, completion_tokens,
               gateway_latency_ms, inference_ms, tokens_per_sec,
               error, created_at
        FROM inference_logs
        WHERE user_id = $1
        ORDER BY created_at DESC
        LIMIT $2
        """,
        user.user_id,
        limit,
    )
    return [
        TelemetryLogOut(
            id=int(r["id"]),
            session_id=r["session_id"],
            message_id=int(r["message_id"]) if r["message_id"] is not None else None,
            model_key=r["model_key"],
            worker_addr=r["worker_addr"],
            status=r["status"],
            http_status=int(r["http_status"]) if r["http_status"] is not None else None,
            prompt_tokens=int(r["prompt_tokens"]) if r["prompt_tokens"] is not None else None,
            completion_tokens=(
                int(r["completion_tokens"]) if r["completion_tokens"] is not None else None
            ),
            gateway_latency_ms=int(r["gateway_latency_ms"]),
            inference_ms=int(r["inference_ms"]) if r["inference_ms"] is not None else None,
            tokens_per_sec=(
                float(r["tokens_per_sec"]) if r["tokens_per_sec"] is not None else None
            ),
            error=r["error"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


@router.get("/summary", response_model=list[TelemetrySummaryItem])
async def get_telemetry_summary(
    window_minutes: int = Query(default=5, ge=1, le=1440),
    user: CurrentUser = Depends(get_current_user),
) -> list[TelemetrySummaryItem]:
    pool = get_pool()
    agg_rows = await pool.fetch(
        """
        SELECT model_key,
               COUNT(*)::int AS requests,
               COUNT(*) FILTER (WHERE status <> 'ok')::int AS errors,
               ROUND(AVG(gateway_latency_ms))::int AS avg_latency_ms,
               ROUND(
                 percentile_cont(0.95) WITHIN GROUP (ORDER BY gateway_latency_ms)
               )::int AS p95_latency_ms,
               ROUND(AVG(tokens_per_sec)::numeric, 2) AS avg_tokens_per_sec
        FROM inference_logs
        WHERE user_id = $1
          AND created_at >= now() - make_interval(mins => $2)
        GROUP BY model_key
        ORDER BY model_key ASC
        """,
        user.user_id,
        window_minutes,
    )

    worker_rows = await pool.fetch(
        """
        SELECT model_key, worker_addr, COUNT(*)::int AS cnt
        FROM inference_logs
        WHERE user_id = $1
          AND created_at >= now() - make_interval(mins => $2)
          AND worker_addr IS NOT NULL
        GROUP BY model_key, worker_addr
        """,
        user.user_id,
        window_minutes,
    )

    workers_by_model: dict[str, dict[str, int]] = {}
    for w in worker_rows:
        workers_by_model.setdefault(w["model_key"], {})[w["worker_addr"]] = int(w["cnt"])

    return [
        TelemetrySummaryItem(
            model_key=r["model_key"],
            requests=int(r["requests"]),
            errors=int(r["errors"]),
            avg_latency_ms=int(r["avg_latency_ms"]),
            p95_latency_ms=int(r["p95_latency_ms"]),
            avg_tokens_per_sec=(
                float(r["avg_tokens_per_sec"])
                if r["avg_tokens_per_sec"] is not None
                else None
            ),
            workers=workers_by_model.get(r["model_key"], {}),
        )
        for r in agg_rows
    ]
