from datetime import datetime, timedelta, timezone

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Response, status

from .config import settings
from .db import get_pool
from .schemas import AuthRequest, AuthResponse, MeResponse
from .security import (
    CurrentUser,
    generate_token,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: AuthRequest) -> AuthResponse:
    pool = get_pool()
    pw_hash = hash_password(payload.password)
    raw_token, token_digest = generate_token()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.token_ttl_hours)

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                user_row = await conn.fetchrow(
                    """
                    INSERT INTO users (username, password_hash)
                    VALUES ($1, $2)
                    RETURNING id, username
                    """,
                    payload.username,
                    pw_hash,
                )
                await conn.execute(
                    """
                    INSERT INTO auth_tokens (token_hash, user_id, expires_at)
                    VALUES ($1, $2, $3)
                    """,
                    token_digest,
                    user_row["id"],
                    expires_at,
                )
    except asyncpg.UniqueViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username is already taken",
        ) from exc

    return AuthResponse(
        user_id=int(user_row["id"]),
        username=user_row["username"],
        token=raw_token,
    )


@router.post("/auth/login", response_model=AuthResponse)
async def login(payload: AuthRequest) -> AuthResponse:
    pool = get_pool()
    user_row = await pool.fetchrow(
        "SELECT id, username, password_hash FROM users WHERE username = $1",
        payload.username,
    )
    if user_row is None or not verify_password(payload.password, user_row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    raw_token, token_digest = generate_token()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.token_ttl_hours)

    await pool.execute(
        """
        INSERT INTO auth_tokens (token_hash, user_id, expires_at)
        VALUES ($1, $2, $3)
        """,
        token_digest,
        user_row["id"],
        expires_at,
    )

    return AuthResponse(
        user_id=int(user_row["id"]),
        username=user_row["username"],
        token=raw_token,
    )


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(user: CurrentUser = Depends(get_current_user)) -> Response:
    pool = get_pool()
    await pool.execute(
        "DELETE FROM auth_tokens WHERE token_hash = $1",
        user.token_hash,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MeResponse)
async def me(user: CurrentUser = Depends(get_current_user)) -> MeResponse:
    return MeResponse(user_id=user.user_id, username=user.username)
