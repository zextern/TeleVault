from __future__ import annotations

"""
Access Code authentication — stateless, no DB storage of codes.

Flow:
  1. Admin calls POST /api/auth/access-code/issue to create a code for a user.
  2. Code = base64url( user_id | tier | expiry_unix ) + "." + HMAC-SHA256 signature
  3. Customer receives the code (shown once, never stored).
  4. Customer calls POST /api/auth/redeem with the code.
  5. Server verifies HMAC signature + expiry, returns a short-lived JWT.
  6. Frontend keeps JWT in a JS module-level variable (memory, not localStorage).
  7. On page close/refresh, the JWT is lost. Customer must re-enter their code.
"""

import base64
import hashlib
import hmac
import json
import logging
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import create_access_token, require_admin, get_current_user
from app.config import get_settings
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.user import TokenResponse, UserMe

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()

# ── Code helpers ───────────────────────────────────────────────────────────────

def _sign(payload_b64: str) -> str:
    """HMAC-SHA256 of the payload using the app secret key."""
    return hmac.new(
        settings.secret_key.encode(),
        payload_b64.encode(),
        hashlib.sha256,
    ).hexdigest()


def issue_access_code(user_id: int, tier: str, days: int = 365) -> str:
    """
    Generate a self-verifying access code. Never stored anywhere.

    Format: <base64url payload>.<hex HMAC>
    Payload JSON: {"uid": user_id, "tier": tier, "exp": unix_ts}
    """
    exp = int((datetime.now(timezone.utc) + timedelta(days=days)).timestamp())
    payload = json.dumps({"uid": user_id, "tier": tier, "exp": exp}, separators=(",", ":"))
    payload_b64 = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    sig = _sign(payload_b64)
    return f"{payload_b64}.{sig}"


def verify_access_code(code: str) -> dict:
    """
    Verify an access code and return its payload.
    Raises HTTPException on invalid/expired code.
    """
    try:
        payload_b64, sig = code.strip().rsplit(".", 1)
    except ValueError:
        raise HTTPException(status_code=401, detail="Malformed access code.")

    # Constant-time signature check
    expected = _sign(payload_b64)
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status_code=401, detail="Invalid access code.")

    # Decode payload
    try:
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode())
    except Exception:
        raise HTTPException(status_code=401, detail="Malformed access code payload.")

    # Expiry check
    if payload.get("exp", 0) < int(datetime.now(timezone.utc).timestamp()):
        raise HTTPException(status_code=401, detail="Access code has expired.")

    return payload


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.post("/access-code/issue", status_code=201)
async def issue_code(
    user_id: int,
    tier: str = "free",
    days: int = 365,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Admin-only: Issue an access code for a user.

    The code is returned ONCE and never stored on the server.
    Give it directly to the customer — they use it to get a session.
    """
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail=f"User {user_id} not found.")

    if tier not in ("free", "paid"):
        raise HTTPException(status_code=400, detail="tier must be free or paid")

    code = issue_access_code(user.id, tier, days)
    log.info("Access code issued: user_id=%d tier=%s expires_days=%d by admin=%s",
             user_id, tier, days, admin.username)

    return {
        "code": code,
        "user_id": user.id,
        "username": user.username,
        "tier": tier,
        "expires_days": days,
        "warning": "This code will not be shown again. Give it directly to the customer.",
    }


_REDEEM_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)


def _check_redeem_rate_limit(client_ip: str, max_attempts: int = 10, window_s: int = 60) -> None:
    now = time.monotonic()
    q = _REDEEM_ATTEMPTS[client_ip]
    while q and now - q[0] > window_s:
        q.popleft()
    if len(q) >= max_attempts:
        raise HTTPException(status_code=429, detail="Too many access-code attempts. Try again shortly.")
    q.append(now)


@router.post("/redeem")
async def redeem_code(
    payload: dict,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Exchange an access code for a short-lived JWT session token.

    The JWT is returned to the frontend and stored IN MEMORY ONLY
    (not localStorage, not sessionStorage). It expires when the browser closes.
    """
    client_ip = request.client.host if request.client else "unknown"
    _check_redeem_rate_limit(client_ip)
    code = payload.get("code", "").strip()
    if not code:
        raise HTTPException(status_code=400, detail="Access code is required.")

    data = verify_access_code(code)
    user_id = data["uid"]
    tier = data.get("tier", "free")

    result = await db.execute(select(User).where(User.id == user_id, User.is_active == True))  # noqa: E712
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="Account not found or disabled.")

    # Sync tier from access code if it changed
    from app.models.user import AccountTier
    try:
        user.tier = AccountTier(tier)
        db.add(user)
    except ValueError:
        pass

    # Issue a short-lived JWT (4 hours — forces re-entry on long idle)
    from datetime import timedelta
    token = create_access_token({"sub": str(user.id)}, expires_delta=timedelta(hours=4))

    log.info("Access code redeemed: user_id=%d tier=%s", user_id, tier)

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": 14400,  # 4 hours in seconds
        "user": UserMe.model_validate(user),
    }


@router.get("/me")
async def me(user: User = Depends(get_current_user)):
    return UserMe.model_validate(user)


@router.put("/me")
async def update_me(
    payload: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import select as sel
    if username := payload.get("username"):
        if username != user.username:
            existing = await db.execute(sel(User).where(User.username == username))
            if existing.scalar_one_or_none():
                raise HTTPException(status_code=409, detail="Username already taken.")
            user.username = username
    if (bio := payload.get("bio")) is not None:
        user.bio = bio
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return UserMe.model_validate(user)
