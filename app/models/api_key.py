from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ApiKeyTier(str):
    free = "free"        # 100 req/day
    starter = "starter"  # 10,000 req/day
    pro = "pro"          # unlimited


# ── API Key ────────────────────────────────────────────────────────────────────

class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    key_prefix: Mapped[str] = mapped_column(String(10), nullable=False)  # first 8 chars for display
    tier: Mapped[str] = mapped_column(String(20), nullable=False, default="free")
    requests_today: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_reset: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    # Tier limits (requests per day). -1 = unlimited
    TIER_LIMITS: dict[str, int] = {
        "free": 100,
        "starter": 10_000,
        "pro": -1,
    }

    @staticmethod
    def generate() -> tuple[str, str]:
        """Return (raw_key, key_hash). Store hash only."""
        raw = "tvk_" + secrets.token_urlsafe(32)
        hashed = hashlib.sha256(raw.encode()).hexdigest()
        return raw, hashed

    @staticmethod
    def hash_key(raw: str) -> str:
        return hashlib.sha256(raw.encode()).hexdigest()

    @property
    def daily_limit(self) -> int:
        return self.TIER_LIMITS.get(self.tier, 100)

    @property
    def is_unlimited(self) -> bool:
        return self.daily_limit == -1

    def within_limit(self) -> bool:
        if self.is_unlimited:
            return True
        return self.requests_today < self.daily_limit

    def increment(self) -> None:
        self.requests_today += 1


# ── File Cache ─────────────────────────────────────────────────────────────────

class FileCache(Base):
    __tablename__ = "file_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # The telegram_file_id from the media record
    file_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    cdn_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    cached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=86400)  # 24h

    def is_expired(self) -> bool:
        age = (datetime.now(timezone.utc) - self.cached_at).total_seconds()
        return age > self.ttl_seconds


# ── Webhook ────────────────────────────────────────────────────────────────────

class Webhook(Base):
    __tablename__ = "webhooks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)  # upload | delete | sync
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
