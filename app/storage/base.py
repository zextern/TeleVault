from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class StorageResult:
    """Returned by every successful upload operation."""
    telegram_file_id: str
    telegram_message_id: int
    telegram_channel_id: int
    channel_type: str          # "public" | "private"
    thumbnail: str | None      # URL or None
    width: int | None
    height: int | None
    duration: float | None
    file_size: int
    mime_type: str | None


class StorageProvider(ABC):
    """Abstract base class for media storage backends."""

    @abstractmethod
    async def upload_file(
        self,
        file_bytes: bytes,
        filename: str,
        mime_type: str | None = None,
        is_private: bool = False,
    ) -> StorageResult:
        """Upload *file_bytes* and return storage metadata."""

    @abstractmethod
    async def delete_file(self, message_id: int, channel_id: int) -> bool:
        """Delete a message (and its media) from the storage channel."""

    @abstractmethod
    async def get_file_download_url(self, file_id: str) -> str | None:
        """Resolve a Telegram file_id to a temporary download URL (if supported)."""

    @abstractmethod
    async def close(self) -> None:
        """Gracefully disconnect / release resources."""
