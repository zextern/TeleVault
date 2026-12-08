from __future__ import annotations

"""
app/routers/public_api.py — TeleVault Public REST API (v1)

Authentication: X-API-Key header (not JWT).
Rate limiting:  O(1) counter-based, enforced by make_api_key_dep().
Pagination:     Cursor-based (keyset), never offset.
Caching:        File fetches check file_cache table before hitting Telegram.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.api_key_auth import require_api_key, require_pro_key, require_starter_key
from app.config import get_settings
from app.database import get_db
from app.models.api_key import ApiKey, FileCache, Webhook
from app.models.media import ChannelType, FileType, Media, MediaTag, Tag
from app.routers.channels import sync_all_active_channels
from app.storage.photo_proxy import telegram_photo_response
from app.storage.factory import get_storage_provider

log = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(prefix="/v1", tags=["public api v1"])

_IMAGE_TYPES = {FileType.image, FileType.gif}
_VIDEO_TYPES = {FileType.video, FileType.audio}

# CDN TTLs
_TTL_IMAGE = 86_400   # 24 h
_TTL_VIDEO = 3_600    # 1 h


# ── Helpers ────────────────────────────────────────────────────────────────────

def _media_out(m: Media) -> dict:
    return {
        "file_id": m.telegram_file_id,
        "media_id": m.id,
        "title": m.title,
        "type": str(m.file_type),
        "mime_type": m.mime_type,
        "size": m.file_size,
        "url": f"/api/media/{m.id}/stream",
        "download_url": f"/api/media/{m.id}/download",
        "thumbnail": m.preview_url,
        "width": m.width,
        "height": m.height,
        "duration": m.duration,
        "uploaded_at": m.created_at.isoformat(),
        "owner_id": m.owner_id,
    }


async def _get_or_build_cdn_url(
    media: Media,
    db: AsyncSession,
) -> str | None:
    """
    Cache-first CDN lookup.
    1. Check file_cache by file_id (O(1) indexed lookup).
    2. If hit and not expired: return CDN URL.
    3. If miss or expired: attempt to push to Cloudflare, store result.
    Returns None if Cloudflare is not configured.
    """
    if media.channel_type == ChannelType.private:
        return None

    cache_key = f"media:{media.id}"
    cf_account = getattr(settings, "cloudflare_account_id", None)
    cf_token = getattr(settings, "cloudflare_api_token", None)
    if not cf_account or not cf_token:
        # Cloudflare not configured — fall back to Telegram proxy
        return None

    # ── Cache lookup ──────────────────────────────────────────────
    cached = (await db.execute(
        select(FileCache).where(FileCache.file_id == cache_key)
    )).scalar_one_or_none()

    if cached and not cached.is_expired():
        log.debug("CDN cache HIT: media_id=%s", media.id)
        return cached.cdn_url

    # ── Cache miss — download from Telegram, push to CF ──────────
    log.info("CDN cache MISS: media_id=%s — fetching from Telegram", media.id)
    storage = get_storage_provider()
    try:
        file_bytes = await storage.download_file(
            message_id=media.telegram_message_id,
            channel_id=media.telegram_channel_id,
        )
    except Exception as exc:
        log.error("Telegram download failed for CDN push: %s", exc)
        return None

    # Push to Cloudflare Images (or R2 presigned URL)
    try:
        cdn_url = await _push_to_cloudflare(
            file_bytes=file_bytes,
            filename=media.original_filename or f"file_{media.id}",
            mime_type=media.mime_type or "application/octet-stream",
            account_id=cf_account,
            api_token=cf_token,
        )
    except Exception as exc:
        log.error("Cloudflare push failed: %s", exc)
        return None

    # Determine TTL
    ttl = _TTL_IMAGE if media.file_type in _IMAGE_TYPES else _TTL_VIDEO

    # Upsert cache record
    if cached:
        cached.cdn_url = cdn_url
        cached.cached_at = datetime.now(timezone.utc)
        cached.ttl_seconds = ttl
        db.add(cached)
    else:
        db.add(FileCache(
            file_id=cache_key,
            cdn_url=cdn_url,
            ttl_seconds=ttl,
        ))

    log.info("CDN cache STORED: media_id=%s ttl=%ds", media.id, ttl)
    return cdn_url


async def _push_to_cloudflare(
    file_bytes: bytes,
    filename: str,
    mime_type: str,
    account_id: str,
    api_token: str,
) -> str:
    """Upload bytes to Cloudflare Images and return the CDN URL."""
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/images/v1"
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            url,
            headers={"Authorization": f"Bearer {api_token}"},
            files={"file": (filename, file_bytes, mime_type)},
        )
    if not resp.is_success:
        raise RuntimeError(f"Cloudflare upload failed: {resp.status_code} {resp.text[:200]}")
    data = resp.json()
    return data["result"]["variants"][0]  # First variant URL


async def _fire_webhooks(
    user_id: int,
    event_type: str,
    payload: dict,
    db: AsyncSession,
) -> None:
    """Fire active webhooks for a user+event combo in the background."""
    result = await db.execute(
        select(Webhook).where(
            Webhook.user_id == user_id,
            Webhook.event_type == event_type,
            Webhook.is_active == True,  # noqa: E712
        )
    )
    hooks = result.scalars().all()
    if not hooks:
        return

    async def _post(url: str) -> None:
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                await c.post(url, json={"event": event_type, **payload})
        except Exception as exc:
            log.warning("Webhook delivery failed [%s]: %s", url, exc)

    await asyncio.gather(*[_post(h.url) for h in hooks], return_exceptions=True)


# ── POST /v1/upload ────────────────────────────────────────────────────────────

from fastapi import File, Form, UploadFile
import mimetypes

@router.post("/upload", status_code=201)
async def v1_upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(...),
    description: str | None = Form(None),
    api_key: ApiKey = Depends(require_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Upload a file to Telegram. Returns file metadata immediately."""
    file_bytes = await file.read()
    size_mb = len(file_bytes) / 1024 / 1024
    if len(file_bytes) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File too large ({size_mb:.1f} MB). Max {settings.max_upload_size_mb} MB.",
        )

    mime_type = file.content_type or mimetypes.guess_type(file.filename or "")[0]
    is_private = False  # API key uploads always go to public channel by default

    storage = get_storage_provider()
    try:
        result = await storage.upload_file(
            file_bytes=file_bytes,
            filename=file.filename or "upload",
            mime_type=mime_type,
            is_private=is_private,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        log.error("v1 upload failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=502, detail=f"Upload failed: {exc}")

    from app.models.media import FileType
    from app.routers.media import _infer_file_type
    file_type = _infer_file_type(mime_type, file.filename or "file")

    from app.models.media import Media
    media = Media(
        telegram_file_id=result.telegram_file_id,
        telegram_message_id=result.telegram_message_id,
        telegram_channel_id=result.telegram_channel_id,
        channel_type=result.channel_type,
        title=title.strip(),
        description=description,
        file_type=file_type,
        mime_type=result.mime_type or mime_type,
        file_size=result.file_size or len(file_bytes),
        thumbnail=result.thumbnail,
        width=result.width,
        height=result.height,
        duration=result.duration,
        original_filename=file.filename,
        owner_id=api_key.user_id,
    )
    db.add(media)
    await db.flush()

    # Fire upload webhooks in background
    background_tasks.add_task(
        _fire_webhooks, api_key.user_id, "upload",
        {"media_id": media.id, "title": title}, db
    )

    return {
        "success": True,
        "file_id": result.telegram_file_id,
        "media_id": media.id,
        "url": f"/api/media/{media.id}/stream",
        "download_url": f"/api/media/{media.id}/download",
        "type": str(file_type),
        "size": result.file_size or len(file_bytes),
        "uploaded_at": media.created_at.isoformat(),
    }


# ── GET /v1/file/{file_id} ─────────────────────────────────────────────────────

@router.get("/file/{media_id}")
async def v1_get_file(
    media_id: int,
    api_key: ApiKey = Depends(require_api_key),
    db: AsyncSession = Depends(get_db),
):
    """
    O(1) file retrieval:
      1. Check file_cache by file_id (indexed) → redirect 302 to CDN URL.
      2. Miss → stream bytes from Telegram.
    """
    from app.models.media import Media
    result = await db.execute(select(Media).where(Media.id == media_id, Media.is_deleted == False))  # noqa: E712
    media = result.scalar_one_or_none()
    if not media:
        raise HTTPException(status_code=404, detail="File not found.")
    is_private = media.channel_type == ChannelType.private
    if is_private and media.owner_id != api_key.user_id:
        raise HTTPException(status_code=404, detail="File not found.")

    if not is_private and media.cdn_url and media.file_type in _IMAGE_TYPES:
        return await telegram_photo_response(media.cdn_url)
    cdn_url = None if media.file_type in _IMAGE_TYPES else await _get_or_build_cdn_url(media, db)
    if cdn_url:
        return RedirectResponse(url=cdn_url, status_code=302)

    # CDN not configured or failed — stream directly from Telegram
    storage = get_storage_provider()
    try:
        file_bytes = await storage.download_file(
            message_id=media.telegram_message_id,
            channel_id=media.telegram_channel_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not retrieve file: {exc}")

    return Response(
        content=file_bytes,
        media_type=media.mime_type or "application/octet-stream",
        headers={"Cache-Control": "private, no-store" if is_private or media.file_type in _IMAGE_TYPES else "public, max-age=3600"},
    )


# ── DELETE /v1/file/{media_id} ─────────────────────────────────────────────────

@router.delete("/file/{media_id}", status_code=204)
async def v1_delete_file(
    media_id: int,
    background_tasks: BackgroundTasks,
    api_key: ApiKey = Depends(require_api_key),
    db: AsyncSession = Depends(get_db),
):
    """Soft-delete a file. Verifies ownership via api_key.user_id."""
    from app.models.media import Media
    result = await db.execute(select(Media).where(Media.id == media_id))
    media = result.scalar_one_or_none()
    if not media:
        raise HTTPException(status_code=404, detail="File not found.")
    if media.owner_id != api_key.user_id:
        raise HTTPException(status_code=403, detail="You do not own this file.")

    media.is_deleted = True
    media.deleted_at = datetime.now(timezone.utc)
    db.add(media)

    # Invalidate CDN cache
    cached = (await db.execute(
        select(FileCache).where(FileCache.file_id == f"media:{media.id}")
    )).scalar_one_or_none()
    if cached:
        await db.delete(cached)

    # Fire delete webhook in background
    background_tasks.add_task(
        _fire_webhooks, api_key.user_id, "delete", {"media_id": media_id}, db
    )


# ── GET /v1/files ──────────────────────────────────────────────────────────────

@router.get("/files")
async def v1_list_files(
    type: str | None = Query(None, description="image | video | audio | gif | pdf | zip | document"),
    tag: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    cursor: int | None = Query(None, description="Last seen media.id — cursor pagination"),
    api_key: ApiKey = Depends(require_api_key),
    db: AsyncSession = Depends(get_db),
):
    """
    Cursor-paginated (keyset) file list. O(log n) via primary key index.
    cursor = last media.id from previous page.
    """
    from app.models.media import Media, MediaTag, Tag

    q = select(Media).where(Media.is_deleted == False, Media.owner_id == api_key.user_id)  # noqa: E712

    if type:
        try:
            ft = FileType(type)
            q = q.where(Media.file_type == ft)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Unknown type: {type}")

    if tag:
        q = (
            q.join(MediaTag, MediaTag.media_id == Media.id)
             .join(Tag, Tag.id == MediaTag.tag_id)
             .where(Tag.slug == tag)
        )

    # Keyset pagination: WHERE id < cursor ORDER BY id DESC
    if cursor:
        q = q.where(Media.id < cursor)

    q = q.order_by(Media.id.desc()).limit(limit)
    items = (await db.execute(q)).scalars().all()

    next_cursor = items[-1].id if len(items) == limit else None

    return {
        "items": [_media_out(m) for m in items],
        "next_cursor": next_cursor,
        "count": len(items),
    }


# ── POST /v1/channel/sync ──────────────────────────────────────────────────────

@router.post("/channel/sync")
async def v1_channel_sync(
    background_tasks: BackgroundTasks,
    api_key: ApiKey = Depends(require_pro_key),
):
    """Queue a sync of the gallery's active public channels with a Pro key."""
    job_id = f"sync_{api_key.user_id}_{uuid4().hex}"
    background_tasks.add_task(_run_channel_sync, job_id, api_key.user_id)
    return {"job_id": job_id, "status": "queued", "message": "Sync started in background."}


async def _run_channel_sync(job_id: str, user_id: int) -> None:
    log.info("Channel sync started: job_id=%s user_id=%d", job_id, user_id)
    result = await sync_all_active_channels(limit_per_channel=120)
    log.info("Channel sync finished: job_id=%s synced=%d channels=%d",
             job_id, result["synced"], result["channels"])


# ── GET /v1/storage/stats ──────────────────────────────────────────────────────

@router.get("/storage/stats")
async def v1_storage_stats(
    api_key: ApiKey = Depends(require_api_key),
    db: AsyncSession = Depends(get_db),
):
    """
    Storage stats for the authenticated API key owner.
    Aggregates are computed live but scoped to the user — acceptable at user scale.
    For platform-wide stats, use pre-computed values from APScheduler (see admin/stats).
    """
    from app.models.media import Media, FileType
    from sqlalchemy import case

    user_q = select(
        func.count(Media.id).label("total_files"),
        func.coalesce(func.sum(Media.file_size), 0).label("total_size"),
        func.sum(case((Media.file_type == FileType.image, 1), else_=0)).label("images"),
        func.sum(case((Media.file_type == FileType.video, 1), else_=0)).label("videos"),
        func.sum(case((Media.file_type == FileType.audio, 1), else_=0)).label("audio"),
        func.sum(case((Media.file_type == FileType.pdf, 1), else_=0)).label("pdfs"),
        func.sum(case((Media.file_type == FileType.gif, 1), else_=0)).label("gifs"),
        func.sum(case((Media.file_type == FileType.zip, 1), else_=0)).label("zips"),
    ).where(Media.owner_id == api_key.user_id, Media.is_deleted == False)  # noqa: E712

    row = (await db.execute(user_q)).one()

    return {
        "total_files": row.total_files,
        "total_size_mb": round((row.total_size or 0) / 1024 / 1024, 2),
        "files_by_type": {
            "image": row.images,
            "video": row.videos,
            "audio": row.audio,
            "pdf": row.pdfs,
            "gif": row.gifs,
            "zip": row.zips,
        },
        "api_calls_today": api_key.requests_today,
        "daily_limit": api_key.daily_limit if not api_key.is_unlimited else "unlimited",
    }


# ── POST /v1/webhooks/register ─────────────────────────────────────────────────

@router.post("/webhooks/register", status_code=201)
async def v1_register_webhook(
    url: str,
    event_type: str,
    api_key: ApiKey = Depends(require_starter_key),
    db: AsyncSession = Depends(get_db),
):
    """
    Register a webhook URL for upload | delete | sync events.
    Requires Starter or Pro tier.
    """
    valid_events = {"upload", "delete", "sync"}
    if event_type not in valid_events:
        raise HTTPException(
            status_code=400,
            detail=f"event_type must be one of: {', '.join(valid_events)}",
        )
    if not url.startswith("https://"):
        raise HTTPException(status_code=400, detail="Webhook URL must use HTTPS.")

    hook = Webhook(user_id=api_key.user_id, url=url, event_type=event_type)
    db.add(hook)
    await db.flush()
    await db.refresh(hook)

    return {
        "id": hook.id,
        "url": hook.url,
        "event_type": hook.event_type,
        "created_at": hook.created_at.isoformat(),
    }


@router.get("/webhooks")
async def v1_list_webhooks(
    api_key: ApiKey = Depends(require_starter_key),
    db: AsyncSession = Depends(get_db),
):
    """List registered webhooks."""
    result = await db.execute(
        select(Webhook).where(Webhook.user_id == api_key.user_id, Webhook.is_active == True)  # noqa: E712
    )
    hooks = result.scalars().all()
    return {"items": [{"id": h.id, "url": h.url, "event_type": h.event_type} for h in hooks]}


@router.delete("/webhooks/{webhook_id}", status_code=204)
async def v1_delete_webhook(
    webhook_id: int,
    api_key: ApiKey = Depends(require_starter_key),
    db: AsyncSession = Depends(get_db),
):
    """Delete a webhook."""
    hook = await db.get(Webhook, webhook_id)
    if not hook or hook.user_id != api_key.user_id:
        raise HTTPException(status_code=404, detail="Webhook not found.")
    await db.delete(hook)
