from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, status

from .db import close_pool, get_pool, init_pool
from .routes_auth import router as auth_router
from .routes_chat import router as chat_router
from .routes_telemetry import router as telemetry_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_pool()
    app.state.http_client = httpx.AsyncClient(
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=40),
    )
    try:
        yield
    finally:
        await app.state.http_client.aclose()
        await close_pool()


app = FastAPI(title="infergate API Gateway", lifespan=lifespan)

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(telemetry_router)


@app.get("/api/health")
async def health() -> dict[str, str]:
    try:
        pool = get_pool()
        await pool.fetchval("SELECT 1")
        return {"status": "ok", "db": "ok"}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from exc
