import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    model_lb_url: str
    context_max_messages: int
    context_max_chars: int
    worker_timeout_s: float
    token_ttl_hours: int
    system_prompt: str


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL",
            "postgresql://infergate:change_me@postgres:5432/infergate",
        ),
        model_lb_url=os.environ.get("MODEL_LB_URL", "http://model-lb").rstrip("/"),
        context_max_messages=int(os.environ.get("CONTEXT_MAX_MESSAGES", "10")),
        context_max_chars=int(os.environ.get("CONTEXT_MAX_CHARS", "6000")),
        worker_timeout_s=float(os.environ.get("WORKER_TIMEOUT_S", "150")),
        token_ttl_hours=int(os.environ.get("TOKEN_TTL_HOURS", "168")),
        system_prompt=os.environ.get(
            "SYSTEM_PROMPT",
            "You are a helpful, concise assistant.",
        ),
    )


settings = load_settings()
