from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base


class TelegramChannel(Base):
    """A public Telegram channel registered for gallery import."""
    __tablename__ = "telegram_channels"

    id            = Column(Integer, primary_key=True, index=True)
    username      = Column(String(128), unique=True, nullable=False, index=True)  # e.g. 'channelname' (no @)
    channel_id    = Column(BigInteger, nullable=True, index=True)                 # numeric Telegram ID, populated after first sync
    title         = Column(String(256), nullable=True)
    description   = Column(Text, nullable=True)
    avatar_url    = Column(String(512), nullable=True)
    member_count  = Column(Integer, default=0)
    image_count   = Column(Integer, default=0)                                    # images imported so far
    sync_from_id  = Column(Integer, default=0)                                    # last message_id synced (for incremental)
    is_active     = Column(Boolean, default=True, nullable=False)
    category_id   = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True)
    last_synced_at= Column(DateTime(timezone=True), nullable=True)
    created_at    = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    category      = relationship("Category", backref="channels")
