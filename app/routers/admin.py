from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_admin
from app.database import get_db
from app.models.media import Media, Report
from app.models.user import AccountTier, User, UserRole

router = APIRouter(prefix="/admin", tags=["admin"])


# ── Stats ──────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def stats(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    total_users = (await db.execute(select(func.count(User.id)))).scalar_one()
    total_media = (await db.execute(select(func.count(Media.id)))).scalar_one()
    deleted_media = (
        await db.execute(
            select(func.count(Media.id)).where(Media.is_deleted == True)  # noqa: E712
        )
    ).scalar_one()
    pending_reports = (
        await db.execute(
            select(func.count(Report.id)).where(Report.status == "pending")
        )
    ).scalar_one()
    paid_users = (
        await db.execute(
            select(func.count(User.id)).where(User.tier == AccountTier.paid)
        )
    ).scalar_one()

    return {
        "total_users": total_users,
        "paid_users": paid_users,
        "total_media": total_media,
        "deleted_media": deleted_media,
        "pending_reports": pending_reports,
    }


# ── Users ──────────────────────────────────────────────────────────────────────

@router.get("/users")
async def list_users(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    role: str | None = Query(None),
    tier: str | None = Query(None),
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    q = select(User)
    if role:
        q = q.where(User.role == role)
    if tier:
        q = q.where(User.tier == tier)
    q = q.order_by(User.created_at.desc())

    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    users = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()

    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [_user_row(u) for u in users],
    }


@router.put("/users/{user_id}")
async def update_user(
    user_id: int,
    payload: dict,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if "role" in payload:
        user.role = UserRole(payload["role"])
    if "tier" in payload:
        user.tier = AccountTier(payload["tier"])
    if "is_active" in payload:
        user.is_active = bool(payload["is_active"])

    db.add(user)
    await db.flush()
    return _user_row(user)


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(
    user_id: int,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    await db.delete(user)


# ── Media moderation ───────────────────────────────────────────────────────────

@router.get("/media")
async def list_all_media(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    deleted: bool = Query(False),
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    q = select(Media)
    if deleted:
        q = q.where(Media.is_deleted == True)  # noqa: E712
    q = q.order_by(Media.created_at.desc())

    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()

    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [_media_row(m) for m in items],
    }


@router.delete("/media/{media_id}", status_code=204)
async def hard_delete_media(
    media_id: int,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Permanently hard-delete a media record and remove it from Telegram."""
    media = await db.get(Media, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found.")

    from app.storage.factory import get_storage_provider
    storage = get_storage_provider()
    try:
        await storage.delete_file(media.telegram_message_id, media.telegram_channel_id)
    except Exception:
        pass  # Best effort

    await db.delete(media)


@router.post("/media/{media_id}/restore")
async def restore_media(
    media_id: int,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    media = await db.get(Media, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found.")
    media.is_deleted = False
    media.deleted_at = None
    db.add(media)
    return {"restored": True}


# ── Reports ────────────────────────────────────────────────────────────────────

@router.get("/reports")
async def list_reports(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    status: str = Query("pending"),
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    q = select(Report).where(Report.status == status).order_by(Report.created_at.desc())
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    reports = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()
    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [
            {
                "id": r.id,
                "media_id": r.media_id,
                "reporter_id": r.reporter_id,
                "reason": r.reason,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
            for r in reports
        ],
    }


@router.put("/reports/{report_id}")
async def resolve_report(
    report_id: int,
    payload: dict,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    report = await db.get(Report, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    report.status = payload.get("status", "reviewed")
    report.admin_note = payload.get("admin_note")
    report.resolved_at = datetime.now(timezone.utc)
    db.add(report)
    return {"updated": True}


# ── Helpers ────────────────────────────────────────────────────────────────────

def _user_row(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "role": str(u.role),
        "tier": str(u.tier),
        "is_active": u.is_active,
        "upload_count": u.upload_count,
        "created_at": u.created_at.isoformat(),
    }


def _media_row(m: Media) -> dict:
    return {
        "id": m.id,
        "title": m.title,
        "file_type": str(m.file_type),
        "category_id": m.category_id,
        "owner_id": m.owner_id,
        "is_deleted": m.is_deleted,
        "like_count": m.like_count,
        "created_at": m.created_at.isoformat(),
        "deleted_at": m.deleted_at.isoformat() if m.deleted_at else None,
    }
