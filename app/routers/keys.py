from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api_key_auth import require_api_key
from app.auth import get_current_user
from app.database import get_db
from app.models.api_key import ApiKey
from app.models.user import User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/keys", tags=["api keys"])

_TIER_LIMITS = {"free": 100, "starter": 10_000, "pro": "unlimited"}


# ── Generate ───────────────────────────────────────────────────────────────────

@router.post("/generate", status_code=201)
async def generate_api_key(
    name: str,
    tier: str = "free",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate a new API key for the authenticated user."""
    if tier not in ("free", "starter", "pro"):
        raise HTTPException(status_code=400, detail="tier must be free | starter | pro")

    # Prevent free users from creating pro keys (they must be upgraded by admin)
    if tier == "pro" and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Only admins can grant Pro tier keys.")
    if tier == "starter" and current_user.role not in ("admin",) and current_user.tier != "paid":
        raise HTTPException(status_code=403, detail="Starter keys require a paid account.")

    raw_key, key_hash = ApiKey.generate()
    api_key = ApiKey(
        user_id=current_user.id,
        name=name.strip(),
        key_hash=key_hash,
        key_prefix=raw_key[:8],
        tier=tier,
    )
    db.add(api_key)
    await db.flush()
    await db.refresh(api_key)

    log.info("API key created: user=%s tier=%s prefix=%s", current_user.username, tier, api_key.key_prefix)

    # Return the raw key ONCE — it will never be shown again
    return {
        "id": api_key.id,
        "name": api_key.name,
        "key": raw_key,  # Only returned on creation
        "prefix": api_key.key_prefix,
        "tier": api_key.tier,
        "daily_limit": _TIER_LIMITS[api_key.tier],
        "created_at": api_key.created_at.isoformat(),
        "warning": "Store this key securely — it will not be shown again.",
    }


# ── List My Keys ───────────────────────────────────────────────────────────────

@router.get("/me")
async def my_api_keys(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all API keys for the authenticated user (no raw keys, only prefixes)."""
    result = await db.execute(
        select(ApiKey)
        .where(ApiKey.user_id == current_user.id)
        .order_by(ApiKey.created_at.desc())
    )
    keys = result.scalars().all()
    return {
        "total": len(keys),
        "items": [
            {
                "id": k.id,
                "name": k.name,
                "prefix": k.key_prefix + "…",
                "tier": k.tier,
                "daily_limit": _TIER_LIMITS.get(k.tier, 100),
                "requests_today": k.requests_today,
                "is_active": k.is_active,
                "created_at": k.created_at.isoformat(),
            }
            for k in keys
        ],
    }


# ── Revoke ─────────────────────────────────────────────────────────────────────

@router.delete("/{key_id}", status_code=204)
async def revoke_api_key(
    key_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revoke (deactivate) an API key."""
    key = await db.get(ApiKey, key_id)
    if not key:
        raise HTTPException(status_code=404, detail="API key not found.")
    if key.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not your key.")
    key.is_active = False
    db.add(key)
    log.info("API key revoked: id=%d user=%s", key_id, current_user.username)


# ── Verify (health-check for key holders) ─────────────────────────────────────

@router.get("/verify")
async def verify_key(api_key: ApiKey = Depends(require_api_key)):
    """Test endpoint — returns key metadata if the key is valid."""
    return {
        "valid": True,
        "prefix": api_key.key_prefix + "…",
        "tier": api_key.tier,
        "requests_today": api_key.requests_today,
        "daily_limit": _TIER_LIMITS.get(api_key.tier, 100),
    }
