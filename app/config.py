from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    jwt_secret: str = Field(min_length=32)
    qr_step_seconds: int = Field(default=20, ge=5, le=300)
    app_base_url: str = "http://localhost:8000"
    default_lang: Literal["en", "ar"] = "en"

    # Not part of the brief's env list; safe defaults.
    upload_dir: str = "/data/uploads"
    test_database_url: str | None = None
    rate_limit_enabled: bool = True
    # Turns on /demo/passport, which puts the seeded demo visitor's passport in the browser. Never in production.
    demo_mode: bool = False
    outbox_worker_enabled: bool = True
    outbox_poll_seconds: float = 5.0

    access_token_minutes: int = 15
    refresh_token_days: int = 7
    consent_token_days: int = 7
    max_upload_bytes: int = 5 * 1024 * 1024

    @field_validator("jwt_secret")
    @classmethod
    def _secret_not_placeholder(cls, v: str) -> str:
        if v.strip().lower() in {"change-me", "changeme", "secret"} or len(set(v)) < 8:
            raise ValueError("JWT_SECRET is too weak; generate a random value")
        return v

    @field_validator("app_base_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def cookies_secure(self) -> bool:
        return self.app_base_url.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
