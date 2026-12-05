from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from .db import get_pool
from .inference import get_model_statuses, send_message
from .schemas import (
    MessageCreate,
    MessageOut,
    ModelInfo,
    SendMessageResponse,
    SessionCreate,
    SessionDetailOut,
    SessionOut,
    SessionUpdate,
)
from .security import CurrentUser, get_current_user

router = APIRouter(prefix="/api", tags=["chat"])


async def _ensure_active_model(model_key: str) -> None:
    pool = get_pool()
    exists = await pool.fetchval(
        "SELECT 1 FROM models WHERE key = $1 AND is_active = TRUE",
        model_key,
    )
    if not exists:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown or inactive model: {model_key}",
        )


def _row_to_session(row) -> SessionOut:
    return SessionOut(
        id=row["id"],
        title=row["title"],
        model_key=row["model_key"],
        updated_at=row["updated_at"],
        message_count=int(row["message_count"]),
    )


@router.get("/models", response_model=list[ModelInfo])
async def list_models(
    request: Request,
    _: CurrentUser = Depends(get_current_user),
) -> list[ModelInfo]:
    return await get_model_statuses(get_pool(), request.app.state.http_client)


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    user: CurrentUser = Depends(get_current_user),
) -> list[SessionOut]:
    pool = get_pool()
    rows = await pool.fetch(
        """
        SELECT s.id, s.title, s.model_key, s.updated_at,
               COUNT(m.id)::int AS message_count
        FROM chat_sessions s
        LEFT JOIN messages m ON m.session_id = s.id
        WHERE s.user_id = $1
        GROUP BY s.id
        ORDER BY s.updated_at DESC
        """,
        user.user_id,
    )
    return [_row_to_session(row) for row in rows]


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreate,
    user: CurrentUser = Depends(get_current_user),
) -> SessionOut:
    await _ensure_active_model(payload.model_key)
    title = payload.title.strip()[:80] if payload.title and payload.title.strip() else "New chat"

    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO chat_sessions (user_id, model_key, title)
        VALUES ($1, $2, $3)
        RETURNING id, title, model_key, updated_at, 0 AS message_count
        """,
        user.user_id,
        payload.model_key,
        title,
    )
    return _row_to_session(row)


@router.get("/sessions/{session_id}", response_model=SessionDetailOut)
async def get_session(
    session_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> SessionDetailOut:
    pool = get_pool()
    session_row = await pool.fetchrow(
        """
        SELECT s.id, s.title, s.model_key, s.updated_at,
               (SELECT COUNT(*)::int FROM messages WHERE session_id = s.id) AS message_count
        FROM chat_sessions s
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

    msg_rows = await pool.fetch(
        """
        SELECT id, role, content, model_key, created_at
        FROM messages
        WHERE session_id = $1
        ORDER BY id ASC
        """,
        session_id,
    )
    messages = [
        MessageOut(
            id=int(m["id"]),
            role=m["role"],
            content=m["content"],
            model_key=m["model_key"],
            created_at=m["created_at"],
        )
        for m in msg_rows
    ]
    return SessionDetailOut(session=_row_to_session(session_row), messages=messages)


@router.patch("/sessions/{session_id}", response_model=SessionOut)
async def update_session(
    session_id: UUID,
    payload: SessionUpdate,
    user: CurrentUser = Depends(get_current_user),
) -> SessionOut:
    if payload.model_key is not None:
        await _ensure_active_model(payload.model_key)

    clean_title = payload.title.strip()[:80] if payload.title is not None else None
    if payload.title is not None and not clean_title:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Session title cannot be blank",
        )

    pool = get_pool()
    row = await pool.fetchrow(
        """
        UPDATE chat_sessions s
        SET title = COALESCE($3, s.title),
            model_key = COALESCE($4, s.model_key),
            updated_at = now()
        WHERE s.id = $1 AND s.user_id = $2
        RETURNING s.id, s.title, s.model_key, s.updated_at,
                  (SELECT COUNT(*)::int FROM messages WHERE session_id = s.id) AS message_count
        """,
        session_id,
        user.user_id,
        clean_title,
        payload.model_key,
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        )
    return _row_to_session(row)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> Response:
    pool = get_pool()
    deleted_id = await pool.fetchval(
        """
        DELETE FROM chat_sessions
        WHERE id = $1 AND user_id = $2
        RETURNING id
        """,
        session_id,
        user.user_id,
    )
    if deleted_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/sessions/{session_id}/messages", response_model=SendMessageResponse)
async def post_message(
    session_id: UUID,
    payload: MessageCreate,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> SendMessageResponse:
    return await send_message(
        get_pool(),
        request.app.state.http_client,
        user,
        session_id,
        payload,
    )
