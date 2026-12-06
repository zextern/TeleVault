from __future__ import annotations

import logging
import mimetypes
import re
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_user, get_optional_user
from app.config import get_settings
from app.database import get_db
from app.models.media import (
    Bookmark,
    Category,
    ChannelType,
    Comment,
    FileType,
    Like,
    Media,
    MediaTag,
    Report,
    Tag,
)
from app.models.user import AccountTier, User, UserRole
from app.schemas.media import (
    BulkAction,
    CommentCreate,
    MediaUpdate,
    ReportCreate,
)
from app.storage.factory import get_storage_provider

log = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(prefix="/media", tags=["media"])

_MIME_TO_FILE_TYPE: dict[str, FileType] = {
    "image/jpeg": FileType.image,
    "image/png": FileType.image,
    "image/webp": FileType.image,
    "image/bmp": FileType.image,
    "image/gif": FileType.gif,
    "video/mp4": FileType.video,
    "video/mpeg": FileType.video,
    "video/quicktime": FileType.video,
    "video/x-msvideo": FileType.video,
    "video/webm": FileType.video,
    "video/x-matroska": FileType.video,
    "audio/mpeg": FileType.audio,
    "audio/ogg": FileType.audio,
    "audio/wav": FileType.audio,
    "application/pdf": FileType.pdf,
    "application/zip": FileType.zip,
    "application/x-zip-compressed": FileType.zip,
    "application/msword": FileType.document,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": FileType.document,
}


_SAFE_INLINE_MIMES: frozenset[str] = frozenset({
    "image/jpeg", "image/png", "image/webp", "image/bmp", "image/gif",
    "video/mp4", "video/webm", "audio/mpeg", "audio/ogg", "audio/wav",
})
_BLOCKED_UPLOAD_MIMES: frozenset[str] = frozenset({
    "image/svg+xml", "text/html", "application/xhtml+xml",
    "application/javascript", "text/javascript",
})
_THUMB_CACHE: OrderedDict[int, tuple[bytes, str]] = OrderedDict()
_THUMB_CACHE_MAX = 256


def _safe_filename(raw: str | None, fallback: str) -> str:
    base = Path(raw or fallback).name
    cleaned = re.sub(r'["\\\r\n;]', "_", base).strip()
    return cleaned or fallback


def _ensure_media_access(media: Media, current_user: User | None) -> None:
    if media.channel_type == ChannelType.private:
        is_admin = current_user is not None and current_user.role == UserRole.admin
        if current_user is None or (media.owner_id != current_user.id and not is_admin):
            raise HTTPException(status_code=403, detail="Private media requires owner authorization.")


def _infer_file_type(mime: str | None, filename: str) -> FileType:
    if mime and mime in _MIME_TO_FILE_TYPE:
        return _MIME_TO_FILE_TYPE[mime]
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    mapping = {
        "jpg": FileType.image, "jpeg": FileType.image, "png": FileType.image,
        "webp": FileType.image, "bmp": FileType.image,
        "gif": FileType.gif,
        "mp4": FileType.video, "avi": FileType.video, "mkv": FileType.video,
        "mov": FileType.video, "webm": FileType.video,
        "mp3": FileType.audio, "wav": FileType.audio, "ogg": FileType.audio,
        "pdf": FileType.pdf,
        "zip": FileType.zip, "rar": FileType.zip, "7z": FileType.zip,
        "doc": FileType.document, "docx": FileType.document, "txt": FileType.document,
    }
    return mapping.get(ext, FileType.other)


def _slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


async def _get_or_create_tag(name: str, db: AsyncSession) -> Tag:
    slug = _slugify(name)
    result = await db.execute(select(Tag).where(Tag.slug == slug))
    tag = result.scalar_one_or_none()
    if not tag:
        tag = Tag(name=name.strip(), slug=slug)
        db.add(tag)
        await db.flush()
    return tag


async def _build_media_response(
    media_id: int,
    db: AsyncSession,
    viewer_user_id: int | None = None,
) -> dict:
    result = await db.execute(
        select(Media)
        .options(
            selectinload(Media.owner),
            selectinload(Media.category),
            selectinload(Media.tags).selectinload(MediaTag.tag),
        )
        .where(Media.id == media_id)
    )
    m = result.scalar_one_or_none()
    if not m:
        raise HTTPException(status_code=404, detail="Media not found.")

    data = _serialize_media(m)

    # Populate viewer-specific like/bookmark flags
    if viewer_user_id:
        liked = (await db.execute(
            select(Like).where(Like.media_id == media_id, Like.user_id == viewer_user_id)
        )).scalar_one_or_none()
        bookmarked = (await db.execute(
            select(Bookmark).where(Bookmark.media_id == media_id, Bookmark.user_id == viewer_user_id)
        )).scalar_one_or_none()
        data["user_liked"] = liked is not None
        data["user_bookmarked"] = bookmarked is not None

    return data


def _serialize_media(m: Media, viewer_user_id: int | None = None) -> dict:
    return {
        "id": m.id,
        "telegram_file_id": m.telegram_file_id,
        "telegram_message_id": m.telegram_message_id,
        "telegram_channel_id": m.telegram_channel_id,
        "channel_type": m.channel_type,
        "title": m.title,
        "description": m.description,
        "file_type": m.file_type,
        "mime_type": m.mime_type,
        "file_size": m.file_size,
        "original_filename": m.original_filename,
        "thumbnail": m.thumbnail,
        "width": m.width,
        "height": m.height,
        "duration": m.duration,
        "view_count": m.view_count,
        "like_count": m.like_count,
        "bookmark_count": m.bookmark_count,
        "comment_count": m.comment_count,
        "is_deleted": m.is_deleted,
        "created_at": m.created_at.isoformat(),
        "updated_at": m.updated_at.isoformat(),
        # Viewer-specific flags — populated by _build_media_response when user is known
        "user_liked": False,
        "user_bookmarked": False,
        "owner": {
            "id": m.owner.id,
            "username": m.owner.username,
            "avatar": m.owner.avatar,
            "tier": m.owner.tier,
        } if m.owner else None,
        "category": {
            "id": m.category.id,
            "name": m.category.name,
            "slug": m.category.slug,
        } if m.category else None,
        "tags": [{"id": mt.tag.id, "name": mt.tag.name, "slug": mt.tag.slug}
                 for mt in m.tags if mt.tag],
    }


# ── Upload ─────────────────────────────────────────────────────────────────────

@router.post("/upload", status_code=201)
async def upload_media(
    file: UploadFile = File(...),
    title: str = Form(...),
    description: str | None = Form(None),
    category_id: int | None = Form(None),
    tags: str = Form(""),  # comma-separated
    channel: str = Form("public"),  # "public" | "private"
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # ── MIME & chunked size check ───────────────────────────────────────
    mime_type = (file.content_type or mimetypes.guess_type(file.filename or "")[0] or "").lower()
    if mime_type in _BLOCKED_UPLOAD_MIMES:
        raise HTTPException(status_code=415, detail="Unsupported or unsafe file type.")
    file_type = _infer_file_type(mime_type, file.filename or "file")

    chunks = bytearray()
    chunk_size = 1024 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        if len(chunks) + len(chunk) > settings.max_upload_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File too large. Max {settings.max_upload_size_mb} MB.",
            )
        chunks.extend(chunk)
    file_bytes = bytes(chunks)
    size_mb = len(file_bytes) / 1024 / 1024

    # Free users always go to public channel regardless of form field
    is_private = (channel == "private" and current_user.tier == AccountTier.paid)

    log.info(
        "Upload request: user=%s file='%s' size=%.2fMB type=%s channel=%s",
        current_user.username, file.filename, size_mb, file_type, "private" if is_private else "public",
    )

    # ── Telegram upload ─────────────────────────────────────────────────
    storage = get_storage_provider()
    try:
        result = await storage.upload_file(
            file_bytes=file_bytes,
            filename=file.filename or "upload",
            mime_type=mime_type,
            is_private=is_private,
        )
    except RuntimeError as exc:
        # Configuration / auth errors — give user actionable message
        log.error("Storage error: %s", exc)
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )
    except Exception as exc:
        log.error("Telegram upload failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"Telegram upload failed: {exc}"
        )

    log.info(
        "Telegram upload OK: message_id=%d file_id=%s channel=%d",
        result.telegram_message_id, result.telegram_file_id, result.telegram_channel_id,
    )

    # ── Save to DB ──────────────────────────────────────────────────────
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
        owner_id=current_user.id,
        category_id=category_id,
    )
    db.add(media)
    await db.flush()

    # Tags
    tag_names = [t.strip() for t in tags.split(",") if t.strip()]
    for tag_name in tag_names:
        tag = await _get_or_create_tag(tag_name, db)
        db.add(MediaTag(media_id=media.id, tag_id=tag.id))
        tag.media_count = (tag.media_count or 0) + 1

    current_user.upload_count = (current_user.upload_count or 0) + 1
    db.add(current_user)

    if category_id:
        cat = await db.get(Category, category_id)
        if cat:
            cat.media_count = (cat.media_count or 0) + 1
            db.add(cat)

    await db.flush()
    media_data = await _build_media_response(media.id, db)

    log.info("Upload complete: media_id=%d title='%s'", media.id, title)
    return {
        "success": True,
        "message": f"'{title}' uploaded successfully to Telegram ({result.channel_type} channel).",
        "media": media_data,
    }


# ── CRUD ───────────────────────────────────────────────────────────────────────

# ── Static sub-paths MUST come before /{media_id} to avoid route shadowing ────────

@router.get("/me/bookmarks")
async def my_bookmarks(
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import func
    q = (
        select(Media)
        .join(Bookmark, Bookmark.media_id == Media.id)
        .where(Bookmark.user_id == current_user.id, Media.is_deleted == False)  # noqa: E712
        .order_by(Bookmark.created_at.desc())
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()
    return {
        "total": total, "page": page, "per_page": per_page,
        "items": [_serialize_media(m) for m in items],
    }


# ── Download / Stream ──────────────────────────────────────────────────────────

@router.get("/{media_id}/download")
async def download_media(
    media_id: int,
    fallback: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    """Serve image directly from Telegram CDN when available (zero proxy).
    Falls back to live Telegram stream when fallback=true or no CDN URL.
    """
    result = await db.execute(select(Media).where(Media.id == media_id))
    media = result.scalar_one_or_none()
    if not media or media.is_deleted:
        raise HTTPException(status_code=404, detail="Media not found.")
    _ensure_media_access(media, current_user)

    # Fast path — redirect directly to Telegram CDN unless fallback requested
    cdn = getattr(media, "cdn_url", None)
    if cdn and not fallback and media.channel_type != ChannelType.private:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url=cdn, status_code=302,
                                headers={"Cache-Control": "public, max-age=86400"})

    # Slow path — stream via Telethon (uploaded media, Telethon-synced, or expired CDN fallback)
    storage = get_storage_provider()
    try:
        file_bytes = await storage.download_file(
            message_id=media.telegram_message_id,
            channel_id=media.telegram_channel_id,
        )
    except Exception as exc:
        msg = str(exc)
        log.error("Download failed for media %d: %s", media_id, msg)
        if "has no downloadable media" in msg:
            media.is_deleted = True
            if media.thumbnail and media.thumbnail.startswith("data:image/") and ";base64," in media.thumbnail:
                import base64
                b64 = media.thumbnail.split(";base64,", 1)[1]
                return Response(content=base64.b64decode(b64), media_type="image/jpeg")
            raise HTTPException(status_code=404, detail="Media was removed from Telegram.")
        raise HTTPException(status_code=502, detail="Could not fetch file from Telegram.")

    if fallback and cdn:
        media.cdn_url = None
        if media.thumbnail and media.thumbnail.startswith("http"):
            media.thumbnail = None

    mime = (media.mime_type or "image/jpeg").lower()
    disp = "inline" if mime in _SAFE_INLINE_MIMES else "attachment"
    fname = _safe_filename(media.original_filename, f"img_{media_id}.jpg")
    cache_hdr = "private, no-store" if media.channel_type == ChannelType.private else "public, max-age=3600, immutable"
    return Response(
        content=file_bytes,
        media_type=mime,
        headers={
            "Content-Disposition": f'{disp}; filename="{fname}"',
            "Content-Length": str(len(file_bytes)),
            "Cache-Control": cache_hdr,
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{media_id}/stream")
async def stream_media(
    media_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    """Stream the file inline — used for in-browser video/audio playback."""
    result = await db.execute(select(Media).where(Media.id == media_id))
    media = result.scalar_one_or_none()
    if not media or media.is_deleted:
        raise HTTPException(status_code=404, detail="Media not found.")
    _ensure_media_access(media, current_user)

    # Increment view count (fire-and-forget)
    media.view_count = (media.view_count or 0) + 1
    db.add(media)

    storage = get_storage_provider()
    try:
        file_bytes = await storage.download_file(
            message_id=media.telegram_message_id,
            channel_id=media.telegram_channel_id,
        )
    except Exception as exc:
        log.error("Stream failed for media %d: %s", media_id, exc)
        raise HTTPException(status_code=502, detail="Could not fetch file from Telegram.")

    mime = (media.mime_type or "application/octet-stream").lower()
    disp = "inline" if mime in _SAFE_INLINE_MIMES else "attachment"
    fname = _safe_filename(media.original_filename, "file")
    return Response(
        content=file_bytes,
        media_type=mime,
        headers={
            "Content-Disposition": f'{disp}; filename="{fname}"',
            "Cache-Control": "private, no-store" if media.channel_type == ChannelType.private else "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{media_id}/thumb")
async def thumb_media(
    media_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    """Return a small preview thumbnail for feed cards.
    For images: fetches from Telegram and resizes to 480px wide.
    For other types: returns a tiny placeholder SVG.
    Responses are cached aggressively by the browser.
    """
    result = await db.execute(select(Media).where(Media.id == media_id))
    media = result.scalar_one_or_none()
    if not media or media.is_deleted:
        raise HTTPException(status_code=404, detail="Media not found.")
    _ensure_media_access(media, current_user)

    # Non-image types: return a placeholder SVG immediately
    ft = str(media.file_type).split(".")[-1]
    if ft not in ("image", "gif"):
        icons = {"video": "🎬", "audio": "🎵", "pdf": "📄", "zip": "🗜️"}
        icon = icons.get(ft, "📦")
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">'
            f'<rect width="400" height="300" fill="#1e1e2e"/>'
            f'<text x="200" y="165" font-size="80" text-anchor="middle">{icon}</text>'
            f'</svg>'
        )
        return Response(
            content=svg.encode(),
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # Image: redirect to CDN if available, otherwise fetch and resize
    cdn = getattr(media, "cdn_url", None)
    if cdn:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url=cdn, status_code=302,
                                headers={"Cache-Control": "public, max-age=86400"})

    # In-memory LRU thumb cache for public media (prevents repeated Telethon RPCs)
    if media.channel_type != ChannelType.private and media_id in _THUMB_CACHE:
        cached_bytes, cached_mime = _THUMB_CACHE[media_id]
        _THUMB_CACHE.move_to_end(media_id)
        return Response(
            content=cached_bytes,
            media_type=cached_mime,
            headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"},
        )

    # Telethon fallback — fetch medium thumb from Telegram and resize
    storage = get_storage_provider()
    try:
        if hasattr(storage, "download_thumb"):
            file_bytes = await storage.download_thumb(
                message_id=media.telegram_message_id,
                channel_id=media.telegram_channel_id,
            )
        else:
            file_bytes = await storage.download_file(
                message_id=media.telegram_message_id,
                channel_id=media.telegram_channel_id,
            )
    except Exception as exc:
        if "has no downloadable media" in str(exc):
            media.is_deleted = True
            await db.commit()
            raise HTTPException(status_code=404, detail="Media deleted on Telegram.")
        log.error("Thumb fetch failed for media %d: %s", media_id, exc)
        raise HTTPException(status_code=502, detail="Could not fetch from Telegram.")

    # Try to resize with Pillow if available
    try:
        import io
        from PIL import Image as PilImage
        img = PilImage.open(io.BytesIO(file_bytes))
        img.thumbnail((480, 480), PilImage.LANCZOS)
        buf = io.BytesIO()
        fmt = "JPEG" if img.mode in ("RGB", "L") else "PNG"
        if img.mode == "RGBA" and fmt == "JPEG":
            img = img.convert("RGB")
        img.save(buf, format=fmt, quality=82, optimize=True)
        out_bytes = buf.getvalue()
        mime = "image/jpeg" if fmt == "JPEG" else "image/png"
    except Exception:
        # Pillow not available or failed — serve original
        out_bytes = file_bytes
        mime = media.mime_type or "image/jpeg"

    if media.channel_type != ChannelType.private:
        _THUMB_CACHE[media_id] = (out_bytes, mime)
        if len(_THUMB_CACHE) > _THUMB_CACHE_MAX:
            _THUMB_CACHE.popitem(last=False)

    return Response(
        content=out_bytes,
        media_type=mime,
        headers={
            "Cache-Control": "private, no-store" if media.channel_type == ChannelType.private else "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{media_id}")
async def get_media(
    media_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    data = await _build_media_response(
        media_id, db, viewer_user_id=current_user.id if current_user else None
    )
    if data.get("channel_type") == ChannelType.private:
        owner_id = (data.get("owner") or {}).get("id")
        is_admin = current_user is not None and current_user.role == UserRole.admin
        if current_user is None or (owner_id != current_user.id and not is_admin):
            raise HTTPException(status_code=403, detail="Private media requires owner authorization.")
    if data["is_deleted"] and (not current_user or current_user.role != "admin"):
        raise HTTPException(status_code=404, detail="Media not found.")

    # Increment view count
    await db.execute(
        update(Media).where(Media.id == media_id).values(view_count=Media.view_count + 1)
    )
    return data


@router.put("/{media_id}")
async def update_media(
    media_id: int,
    payload: MediaUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Media).where(Media.id == media_id))
    media = result.scalar_one_or_none()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found.")
    if media.owner_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not your media.")

    if payload.title is not None:
        media.title = payload.title
    if payload.description is not None:
        media.description = payload.description
    if payload.category_id is not None:
        media.category_id = payload.category_id

    if payload.tags is not None:
        # Remove old tags
        await db.execute(
            select(MediaTag).where(MediaTag.media_id == media_id)
        )
        old_tags = (
            await db.execute(select(MediaTag).where(MediaTag.media_id == media_id))
        ).scalars().all()
        for mt in old_tags:
            await db.delete(mt)
        # Add new tags
        for tag_name in payload.tags:
            tag = await _get_or_create_tag(tag_name, db)
            db.add(MediaTag(media_id=media.id, tag_id=tag.id))

    db.add(media)
    await db.flush()
    return await _build_media_response(media_id, db)


@router.delete("/{media_id}", status_code=204)
async def delete_media(
    media_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Media).where(Media.id == media_id))
    media = result.scalar_one_or_none()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found.")
    if media.owner_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not your media.")

    # Soft delete
    media.is_deleted = True
    media.deleted_at = datetime.now(timezone.utc)
    db.add(media)

    # Delete from Telegram storage (best effort)
    storage = get_storage_provider()
    try:
        await storage.delete_file(media.telegram_message_id, media.telegram_channel_id)
    except Exception as exc:
        log.warning("Could not delete Telegram message %d: %s", media.telegram_message_id, exc)


# ── Related ────────────────────────────────────────────────────────────────────

@router.get("/{media_id}/related")
async def related_media(media_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Media).where(Media.id == media_id))
    media = result.scalar_one_or_none()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found.")

    # Find related by shared tags
    tag_ids = [mt.tag_id for mt in (
        await db.execute(select(MediaTag).where(MediaTag.media_id == media_id))
    ).scalars().all()]

    if tag_ids:
        related_q = (
            select(Media)
            .join(MediaTag, Media.id == MediaTag.media_id)
            .where(
                MediaTag.tag_id.in_(tag_ids),
                Media.id != media_id,
                Media.is_deleted == False,  # noqa: E712
            )
            .limit(12)
        )
    else:
        related_q = (
            select(Media)
            .where(
                Media.category_id == media.category_id,
                Media.id != media_id,
                Media.is_deleted == False,  # noqa: E712
            )
            .limit(12)
        )

    related = (await db.execute(related_q)).scalars().all()
    return [_serialize_media(m) for m in related]


# ── Likes ──────────────────────────────────────────────────────────────────────

@router.post("/{media_id}/like", status_code=201)
async def like_media(
    media_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    existing = (
        await db.execute(
            select(Like).where(Like.user_id == current_user.id, Like.media_id == media_id)
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Already liked.")

    db.add(Like(user_id=current_user.id, media_id=media_id))
    await db.execute(
        update(Media).where(Media.id == media_id).values(like_count=Media.like_count + 1)
    )
    return {"liked": True}


@router.delete("/{media_id}/like", status_code=200)
async def unlike_media(
    media_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Like).where(Like.user_id == current_user.id, Like.media_id == media_id)
    )
    like = result.scalar_one_or_none()
    if not like:
        raise HTTPException(status_code=404, detail="Not liked.")
    await db.delete(like)
    await db.execute(
        update(Media).where(Media.id == media_id).values(
            like_count=Media.like_count - 1
        )
    )
    return {"liked": False}


# ── Bookmarks ──────────────────────────────────────────────────────────────────

@router.post("/{media_id}/bookmark", status_code=201)
async def bookmark_media(
    media_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    existing = (
        await db.execute(
            select(Bookmark).where(
                Bookmark.user_id == current_user.id, Bookmark.media_id == media_id
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Already bookmarked.")
    db.add(Bookmark(user_id=current_user.id, media_id=media_id))
    await db.execute(
        update(Media).where(Media.id == media_id).values(
            bookmark_count=Media.bookmark_count + 1
        )
    )
    return {"bookmarked": True}


@router.delete("/{media_id}/bookmark")
async def remove_bookmark(
    media_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Bookmark).where(
            Bookmark.user_id == current_user.id, Bookmark.media_id == media_id
        )
    )
    bm = result.scalar_one_or_none()
    if not bm:
        raise HTTPException(status_code=404, detail="Not bookmarked.")
    await db.delete(bm)
    await db.execute(
        update(Media).where(Media.id == media_id).values(
            bookmark_count=Media.bookmark_count - 1
        )
    )
    return {"bookmarked": False}


# ── Comments ───────────────────────────────────────────────────────────────────

@router.post("/{media_id}/comment", status_code=201)
async def add_comment(
    media_id: int,
    payload: CommentCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    comment = Comment(
        user_id=current_user.id,
        media_id=media_id,
        parent_id=payload.parent_id,
        content=payload.content,
    )
    db.add(comment)
    await db.execute(
        update(Media).where(Media.id == media_id).values(
            comment_count=Media.comment_count + 1
        )
    )
    await db.flush()
    await db.refresh(comment)
    return {
        "id": comment.id,
        "content": comment.content,
        "parent_id": comment.parent_id,
        "created_at": comment.created_at.isoformat(),
        "username": current_user.username,
        "avatar": current_user.avatar,
    }


@router.get("/{media_id}/comments")
async def get_comments(
    media_id: int,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import func
    q = (
        select(Comment, User)
        .join(User, Comment.user_id == User.id)
        .where(Comment.media_id == media_id, Comment.is_deleted == False)  # noqa: E712
        .order_by(Comment.created_at.asc())
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    rows = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).all()
    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [
            {
                "id": c.id,
                "content": c.content,
                "parent_id": c.parent_id,
                "created_at": c.created_at.isoformat(),
                "username": u.username,
                "avatar": u.avatar,
            }
            for c, u in rows
        ],
    }


@router.delete("/comments/{comment_id}", status_code=204)
async def delete_comment(
    comment_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Comment).where(Comment.id == comment_id))
    comment = result.scalar_one_or_none()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found.")
    if comment.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not your comment.")
    comment.is_deleted = True
    db.add(comment)


# ── Reports ────────────────────────────────────────────────────────────────────

@router.post("/{media_id}/report", status_code=201)
async def report_media(
    media_id: int,
    payload: ReportCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    db.add(Report(reporter_id=current_user.id, media_id=media_id, reason=payload.reason))
    return {"reported": True}


# ── Bulk actions ───────────────────────────────────────────────────────────────

@router.post("/bulk")
async def bulk_action(
    payload: BulkAction,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Media).where(
            Media.id.in_(payload.media_ids),
            Media.owner_id == current_user.id,
        )
    )
    items = result.scalars().all()
    if not items:
        raise HTTPException(status_code=404, detail="No matching media found.")

    if payload.action == "delete":
        for m in items:
            m.is_deleted = True
            m.deleted_at = datetime.now(timezone.utc)
            db.add(m)

    elif payload.action == "add_tag" and payload.value:
        tag = await _get_or_create_tag(payload.value, db)
        for m in items:
            existing = (
                await db.execute(
                    select(MediaTag).where(
                        MediaTag.media_id == m.id, MediaTag.tag_id == tag.id
                    )
                )
            ).scalar_one_or_none()
            if not existing:
                db.add(MediaTag(media_id=m.id, tag_id=tag.id))

    elif payload.action == "remove_tag" and payload.value:
        tag_slug = _slugify(payload.value)
        tag = (await db.execute(select(Tag).where(Tag.slug == tag_slug))).scalar_one_or_none()
        if tag:
            for m in items:
                mt = (
                    await db.execute(
                        select(MediaTag).where(
                            MediaTag.media_id == m.id, MediaTag.tag_id == tag.id
                        )
                    )
                ).scalar_one_or_none()
                if mt:
                    await db.delete(mt)

    else:
        raise HTTPException(status_code=400, detail=f"Unknown action: {payload.action}")

    return {"affected": len(items)}
