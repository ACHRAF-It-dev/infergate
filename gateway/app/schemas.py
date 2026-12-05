from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class AuthRequest(BaseModel):
    username: str = Field(..., pattern=r"^[a-z0-9_]{3,32}$")
    password: str = Field(..., min_length=6, max_length=128)


class AuthResponse(BaseModel):
    user_id: int
    username: str
    token: str


class MeResponse(BaseModel):
    user_id: int
    username: str


class ModelInfo(BaseModel):
    key: str
    display_name: str
    params_millions: int
    status: str


class SessionCreate(BaseModel):
    model_key: str = Field(..., min_length=1, max_length=16)
    title: Optional[str] = Field(default=None, max_length=80)


class SessionUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=80)
    model_key: Optional[str] = Field(default=None, min_length=1, max_length=16)


class SessionOut(BaseModel):
    id: UUID
    title: str
    model_key: str
    updated_at: datetime
    message_count: int = 0


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    model_key: Optional[str] = None
    created_at: datetime


class SessionDetailOut(BaseModel):
    session: SessionOut
    messages: list[MessageOut]


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)
    max_tokens: int = Field(default=256, ge=16, le=512)
    temperature: float = Field(default=0.7, ge=0.0, le=1.5)
    seed: Optional[int] = None

    @field_validator("content")
    @classmethod
    def validate_non_empty_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message content cannot be blank")
        return value


class InferenceTelemetryOut(BaseModel):
    model_key: str
    worker_addr: Optional[str] = None
    gateway_latency_ms: int
    inference_ms: Optional[int] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    tokens_per_sec: Optional[float] = None


class SendMessageResponse(BaseModel):
    user_message: MessageOut
    assistant_message: MessageOut
    telemetry: InferenceTelemetryOut


class TelemetryLogOut(BaseModel):
    id: int
    session_id: Optional[UUID] = None
    message_id: Optional[int] = None
    model_key: str
    worker_addr: Optional[str] = None
    status: str
    http_status: Optional[int] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    gateway_latency_ms: int
    inference_ms: Optional[int] = None
    tokens_per_sec: Optional[float] = None
    error: Optional[str] = None
    created_at: datetime


class TelemetrySummaryItem(BaseModel):
    model_key: str
    requests: int
    errors: int
    avg_latency_ms: int
    p95_latency_ms: int
    avg_tokens_per_sec: Optional[float] = None
    workers: dict[str, int]
