from __future__ import annotations

from functools import lru_cache
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_name: str = "TeleVault"
    app_host: str = "127.0.0.1"
    app_port: int = 4173
    debug: bool = False

    # Security
    secret_key: str = "dev-secret-key-change-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 10080  # 7 days
    cors_origins: list[str] = ["http://127.0.0.1:4173", "http://localhost:4173"]

    # Database
    database_url: str = "sqlite+aiosqlite:///./televault.db"

    # Telegram MTProto
    telegram_api_id: int = 0
    telegram_api_hash: str = ""
    telegram_phone: str = ""
    telegram_session_name: str = "televault"

    # Storage channels
    telegram_public_channel_id: int = 0
    telegram_private_channel_id: int = 0

    # Admin bootstrap
    admin_username: str = "admin"
    admin_email: str = "admin@example.com"
    admin_password: str = "ChangeMe123!"

    # Upload limits
    max_upload_size_mb: int = 2048

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @field_validator("telegram_api_id", mode="before")
    @classmethod
    def coerce_api_id(cls, v: object) -> int:
        try:
            return int(v)
        except (TypeError, ValueError):
            return 0


@lru_cache
def get_settings() -> Settings:
    return Settings()
