from __future__ import annotations

from functools import lru_cache

from app.storage.base import StorageProvider
from app.storage.telegram import TelegramStorageProvider


@lru_cache(maxsize=1)
def get_storage_provider() -> StorageProvider:
    """
    Factory that returns the configured StorageProvider singleton.

    To add a new backend (e.g. S3, local disk):
      1. Create a class that inherits StorageProvider
      2. Add a config key (e.g. STORAGE_BACKEND=s3)
      3. Instantiate it here based on that key

    The rest of the application never imports a concrete provider directly.
    """
    return TelegramStorageProvider()
