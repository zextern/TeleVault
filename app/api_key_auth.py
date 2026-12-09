from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_key import ApiKey
from app.models.user import User

log = logging.getLogger(__name__)

_RATE_LIMIT_HEADERS = {
    "free": "100",
    "starter": "10000",
    "pro": "unlimited",
}


async def verify_api_key(
    x_api_key: str = Header(..., alias="X-API-Key"),
    db: AsyncSession = None,  # injected via Depends in routes
) -> ApiKey:
    """
    FastAPI dependency that validates an API key from the X-API-Key header.

    Rate limiting is O(1):
      - requests_today is a pre-incremented counter column (no COUNT queries).
      - Daily reset runs via APScheduler (see jobs/scheduler.py).
    """
    raise NotImplementedError("Use get_verified_api_key(db) dependency instead")


def make_api_key_dep(required_tier: str | None = None):
    """
    Factory that returns a FastAPI Depends-compatible async function.

    Usage:
        @router.get("/endpoint")
        async def handler(api_key: ApiKey = Depends(make_api_key_dep())):
            ...

        # Pro-only:
        @router.post("/sync")
        async def handler(api_key: ApiKey = Depends(make_api_key_dep("pro"))):
            ...
    """
    from fastapi import Depends
    from app.database import get_db

    async def _dep(
        x_api_key: str = Header(..., alias="X-API-Key"),
        db: AsyncSession = Depends(get_db),
    ) -> ApiKey:
        key_hash = ApiKey.hash_key(x_api_key)
        result = await db.execute(
            select(ApiKey).join(User, User.id == ApiKey.user_id)
            .where(ApiKey.key_hash == key_hash, ApiKey.is_active.is_(True), User.is_active.is_(True))
        )
        api_key = result.scalar_one_or_none()

        if not api_key:
            raise HTTPException(
                status_code=401,
                detail="Invalid or inactive API key.",
                headers={"WWW-Authenticate": "ApiKey"},
            )

        # Tier gate
        if required_tier == "pro" and api_key.tier not in ("pro",):
            raise HTTPException(
                status_code=403,
                detail="This endpoint requires a Pro tier API key.",
            )
        if required_tier == "starter" and api_key.tier not in ("starter", "pro"):
            raise HTTPException(
                status_code=403,
                detail="This endpoint requires a Starter or Pro tier API key.",
            )

        # O(1) rate limit check
        if not api_key.within_limit():
            limit = api_key.daily_limit
            raise HTTPException(
                status_code=429,
                detail=f"Daily rate limit of {limit} requests exceeded.",
                headers={
                    "Retry-After": "86400",
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": "86400",
                },
            )

        # Increment counter and persist
        api_key.increment()
        db.add(api_key)

        return api_key

    return _dep


# Convenience pre-built deps
require_api_key = make_api_key_dep()
require_starter_key = make_api_key_dep("starter")
require_pro_key = make_api_key_dep("pro")
