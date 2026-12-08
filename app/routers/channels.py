from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from weakref import WeakValueDictionary

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.models.channel import TelegramChannel
from app.models.media import Category, ChannelType, FileType, Media
from app.models.user import User
from app.services.categorizer import classify_channel, classify_media, is_spam_or_ad
from app.storage.factory import get_storage_provider

log = logging.getLogger(__name__)
router = APIRouter(prefix="/channels", tags=["channels"])
ROOT = Path(__file__).resolve().parents[2]
CHANNELS_FILE = ROOT / "channels.json"
_sync_locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()


def _normalize_channel_username(raw: str) -> str:
    s = (raw or "").strip()
    for prefix in ("https://t.me/s/", "http://t.me/s/", "https://t.me/", "http://t.me/", "t.me/s/", "t.me/"):
        if s.lower().startswith(prefix):
            s = s[len(prefix):]
            break
    s = s.split("?")[0].split("/")[0].lstrip("@").strip()
    return s


async def _load_category_tuples(db: AsyncSession) -> list[tuple[int, str, str, str | None]]:
    rows = (await db.execute(select(Category.id, Category.name, Category.slug, Category.description))).all()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


class ChannelAdd(BaseModel):
    username: str
    category_id: int | None = None

class ChannelUpdate(BaseModel):
    category_id: int | None = None


def _require_admin(user: User) -> User:
    from app.models.user import UserRole
    if not user or user.role != UserRole.admin:
        raise HTTPException(status_code=403, detail="Admin required.")
    return user


async def bootstrap_public_channels() -> int:
    if not CHANNELS_FILE.exists():
        log.info("channels.json not found; skipping public channel bootstrap.")
        return 0

    try:
        payload = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        log.warning("Could not read channels.json: %s", exc)
        return 0

    if not isinstance(payload, list):
        log.warning("channels.json must contain a list of channels.")
        return 0

    from app.database import async_session_factory
    inserted = 0

    async with async_session_factory() as db:
        # Seed default categories only on an empty database
        cat_count = (await db.execute(select(func.count(Category.id)))).scalar() or 0
        if cat_count == 0:
            default_cats = [
                ("Celebrities", "celebrities", "🌟"), ("Cars", "cars", "🚗"),
                ("Cartoons", "cartoons", "🎨"), ("Nature", "nature", "🌿"),
                ("Closeups", "closeups", "🔍"), ("Movies", "movies", "🎬"),
                ("Songs", "songs", "🎵"), ("Cats", "cats", "🐱"),
                ("Dogs", "dogs", "🐕"), ("Animals", "animals", "🦁"),
                ("Birds", "birds", "🐦"), ("Gadgets", "gadgets", "📱"),
                ("Biology", "biology", "🧬"), ("Adult", "adult", "🔞"),
                ("Anime", "anime", "⛩️"), ("Sports", "sports", "⚽"),
                ("Food", "food", "🍕"), ("Travel", "travel", "✈️"),
                ("Architecture", "architecture", "🏛️"), ("Art", "art", "🎭"),
            ]
            for name, slug, icon in default_cats:
                db.add(Category(name=name, slug=slug, icon=icon))
            await db.flush()
            log.info("Seeded %d default categories", len(default_cats))

        # Seed initial channels from channels.json only once when DB has no channels yet,
        # so channels edited or removed via the web UI stay exactly as configured.
        ch_count = (await db.execute(select(func.count(TelegramChannel.id)))).scalar() or 0
        if ch_count > 0:
            await db.commit()
            return 0

        for item in payload:
            if not isinstance(item, dict):
                continue
            username = str(item.get("username") or item.get("slug") or "").strip().lstrip("@")
            if not username:
                continue

            existing = (
                await db.execute(select(TelegramChannel).where(TelegramChannel.username == username))
            ).scalar_one_or_none()
            if existing:
                continue

            title = item.get("displayName") or username
            description = item.get("description") or None
            avatar_url = item.get("coverImage") or None

            # Resolve category from channels.json
            cat_name = item.get("category")
            cat_id = None
            if cat_name:
                cat_slug = cat_name.lower().strip().replace(" ", "-")
                cat_row = (await db.execute(
                    select(Category).where(Category.slug == cat_slug)
                )).scalar_one_or_none()
                if cat_row:
                    cat_id = cat_row.id

            if existing:
                existing.is_active = True
                existing.title = existing.title or title
                existing.description = existing.description or description
                existing.avatar_url = existing.avatar_url or avatar_url
                if cat_id and not existing.category_id:
                    existing.category_id = cat_id
                continue

            db.add(
                TelegramChannel(
                    username=username,
                    title=title,
                    description=description,
                    avatar_url=avatar_url,
                    category_id=cat_id,
                    is_active=True,
                )
            )
            inserted += 1

        await db.commit()

    log.info("Bootstrapped %d public channels from channels.json", inserted)
    return inserted


async def sync_all_active_channels(limit_per_channel: int = 200) -> dict:
    from app.database import async_session_factory

    async with async_session_factory() as db:
        channels = (
            await db.execute(
                select(TelegramChannel)
                .where(TelegramChannel.is_active == True)  # noqa: E712
                .order_by(TelegramChannel.last_synced_at.asc().nulls_first(), TelegramChannel.id)
            )
        ).scalars().all()

    synced = 0
    for channel in channels:
        try:
            if await _do_sync(channel.id, limit=limit_per_channel):
                synced += 1
        except Exception as exc:
            log.warning("Bulk sync failed for @%s: %s", channel.username, exc)

    return {"channels": len(channels), "synced": synced}


@router.get("")
async def list_channels(db: AsyncSession = Depends(get_db)):
    count_rows = (
        await db.execute(
            select(Media.source_channel_id, func.count(Media.id))
            .where(Media.is_deleted == False, Media.source_channel_id.isnot(None))  # noqa: E712
            .group_by(Media.source_channel_id)
        )
    ).all()
    count_map = {row[0]: row[1] for row in count_rows}

    result = await db.execute(
        select(TelegramChannel)
        .options(selectinload(TelegramChannel.category))
        .where(TelegramChannel.is_active == True)  # noqa: E712
        .order_by(TelegramChannel.title)
    )
    channels = result.scalars().all()
    return [
        {
            "id": c.id,
            "username": c.username,
            "category_id": c.category_id,
            "category_name": c.category.name if c.category else None,
            "title": c.title or c.username,
            "description": c.description,
            "avatar_url": c.avatar_url,
            "member_count": c.member_count,
            "image_count": count_map.get(c.id, 0),
            "last_synced_at": c.last_synced_at.isoformat() if c.last_synced_at else None,
        }
        for c in channels
    ]


@router.post("/admin")
async def add_channel(
    body: ChannelAdd,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
    username = _normalize_channel_username(body.username)
    if not username:
        raise HTTPException(status_code=400, detail="Enter a valid Telegram channel username or t.me link.")

    cats = await _load_category_tuples(db)
    cat_id = body.category_id
    if cat_id is None:
        cat_id = classify_channel(username, None, None, cats)

    existing = (
        await db.execute(select(TelegramChannel).where(TelegramChannel.username == username))
    ).scalar_one_or_none()
    if existing:
        if existing.is_active:
            raise HTTPException(status_code=409, detail="Channel already exists.")
        existing.is_active = True
        existing.category_id = body.category_id if body.category_id is not None else cat_id
        await db.commit()
        await db.refresh(existing)
        background_tasks.add_task(_do_sync, existing.id)
        return {
            "id": existing.id,
            "username": existing.username,
            "category_id": existing.category_id,
            "message": f"Channel @{existing.username} added and syncing started.",
        }

    ch = TelegramChannel(username=username, category_id=cat_id)
    db.add(ch)
    await db.commit()
    await db.refresh(ch)
    background_tasks.add_task(_do_sync, ch.id)
    return {
        "id": ch.id,
        "username": ch.username,
        "category_id": ch.category_id,
        "message": f"Channel @{ch.username} added and syncing started.",
    }


@router.post("/admin/auto-sort")
async def auto_sort_media(
    force_content: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Sort all active Telegram channel images into matching categories."""
    _require_admin(current_user)
    cats = await _load_category_tuples(db)
    if not cats:
        return {"processed": 0, "updated": 0}

    ch_rows = (
        await db.execute(select(TelegramChannel).where(TelegramChannel.is_active == True))  # noqa: E712
    ).scalars().all()
    ch_map = {c.id: c for c in ch_rows}

    # Auto-assign categories to uncategorized channels first
    for ch in ch_rows:
        if ch.category_id is None:
            inferred_ch = classify_channel(ch.username, ch.title, ch.description, cats)
            if inferred_ch is not None:
                ch.category_id = inferred_ch

    media_rows = (
        await db.execute(
            select(Media).where(Media.is_deleted == False, Media.file_type == FileType.image)  # noqa: E712
        )
    ).scalars().all()

    updated = 0
    for m in media_rows:
        if is_spam_or_ad(m.title, m.description):
            m.is_deleted = True
            updated += 1
            continue
        ch = ch_map.get(m.source_channel_id) if m.source_channel_id else None
        new_cat = classify_media(
            title=m.title,
            description=m.description,
            channel_category_id=ch.category_id if ch else m.category_id,
            channel_username=ch.username if ch else None,
            channel_title=ch.title if ch else None,
            categories=cats,
            force_content_sort=force_content,
        )
        if new_cat is not None and new_cat != m.category_id:
            m.category_id = new_cat
            updated += 1

    await db.commit()
    return {
        "processed": len(media_rows),
        "updated": updated,
        "message": f"Sorted {len(media_rows)} photos ({updated} recategorized).",
    }


@router.delete("/admin/{channel_id}")
async def remove_channel(
    channel_id: int,
    purge_media: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
    ch = (
        await db.execute(select(TelegramChannel).where(TelegramChannel.id == channel_id))
    ).scalar_one_or_none()
    if not ch:
        raise HTTPException(status_code=404, detail="Channel not found.")
    ch.is_active = False
    if purge_media:
        await db.execute(
            update(Media)
            .where(Media.source_channel_id == channel_id)
            .values(is_deleted=True)
        )
        ch.image_count = 0
    await db.commit()
    msg = f"Channel @{ch.username} and its photos removed." if purge_media else f"Channel @{ch.username} removed."
    return {"message": msg}


@router.put("/admin/{channel_id}")
async def update_channel(
    channel_id: int,
    body: ChannelUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
    ch = (
        await db.execute(select(TelegramChannel).where(TelegramChannel.id == channel_id))
    ).scalar_one_or_none()
    if not ch:
        raise HTTPException(status_code=404, detail="Channel not found.")

    if "category_id" in body.model_fields_set:
        ch.category_id = body.category_id
        if body.category_id is not None:
            await db.execute(
                update(Media)
                .where(Media.source_channel_id == channel_id, Media.is_deleted == False)  # noqa: E712
                .values(category_id=body.category_id)
            )
        else:
            cats = await _load_category_tuples(db)
            ch_media = (
                await db.execute(
                    select(Media).where(Media.source_channel_id == channel_id, Media.is_deleted == False)  # noqa: E712
                )
            ).scalars().all()
            for m in ch_media:
                m.category_id = classify_media(
                    m.title, m.description, None, ch.username, ch.title, cats, force_content_sort=True
                )

    await db.commit()
    await db.refresh(ch)
    return {"id": ch.id, "username": ch.username, "category_id": ch.category_id, "message": "Channel updated."}


@router.post("/admin/{channel_id}/sync")
async def sync_channel(
    channel_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
    ch = (
        await db.execute(select(TelegramChannel).where(TelegramChannel.id == channel_id))
    ).scalar_one_or_none()
    if not ch:
        raise HTTPException(status_code=404, detail="Channel not found.")
    background_tasks.add_task(_do_sync, channel_id)
    return {"message": f"Sync started for @{ch.username}. Images will appear shortly."}


async def _do_sync(channel_id: int, limit: int = 200) -> bool:
    lock = _sync_locks.setdefault(channel_id, asyncio.Lock())
    async with lock:
        return await _sync_channel(channel_id, limit)


async def _sync_channel(channel_id: int, limit: int) -> bool:
    from app.database import async_session_factory
    from app.models.user import User as UserModel

    async with async_session_factory() as db:
        ch = (
            await db.execute(select(TelegramChannel).where(TelegramChannel.id == channel_id))
        ).scalar_one_or_none()
        if not ch or not ch.is_active:
            return False

        storage = get_storage_provider()
        try:
            images = await storage.fetch_channel_images(
                channel_username=ch.username,
                limit=limit,
                min_id=ch.sync_from_id or 0,
            )
        except Exception as exc:
            msg = str(exc)
            log.error("Channel sync failed for @%s: %s", ch.username, msg)
            if any(err in msg for err in ("Nobody is using", "No user has", "Cannot find any entity")):
                ch.is_active = False
                await db.commit()
                log.info("Deactivated unreachable channel @%s", ch.username)
            return False

        try:
            client = await storage._get_client()
            entity = await client.get_entity(ch.username)
            ch.channel_id = entity.id
            ch.title = getattr(entity, "title", None) or ch.title or ch.username
            ch.description = getattr(entity, "about", None) or ch.description
            participants = getattr(entity, "participants_count", None)
            ch.member_count = int(participants) if participants else (ch.member_count or 0)
        except Exception:
            pass

        cats = await _load_category_tuples(db)
        if ch.category_id is None:
            inferred_ch = classify_channel(ch.username, ch.title, ch.description, cats)
            if inferred_ch is not None:
                ch.category_id = inferred_ch

        imported = 0
        last_msg_id = ch.sync_from_id or 0
        admin = (
            await db.execute(select(UserModel).where(UserModel.role == "admin"))
        ).scalar_one_or_none()
        owner_id = admin.id if admin else 1

        # Telegram message IDs are local to a channel. The registered source
        # stays stable when a sync gains or loses access to Telethon.
        existing_media = (await db.scalars(
            select(Media)
            .where(
                Media.source_channel_id == channel_id,
                Media.telegram_message_id.in_({img["message_id"] for img in images}),
            )
            .order_by(Media.is_deleted, Media.id)
        )).all()
        media_by_message = {}
        for media in existing_media:
            media_by_message.setdefault(media.telegram_message_id, media)

        for img in images:
            message_id = img["message_id"]
            telegram_channel_id = img["channel_id"] or ch.channel_id or 0
            dup = media_by_message.get(message_id)
            if dup:
                if telegram_channel_id:
                    dup.telegram_channel_id = telegram_channel_id
                if img.get("cdn_url") and dup.cdn_url != img["cdn_url"]:
                    dup.cdn_url = img["cdn_url"]
                    dup.thumbnail = img["cdn_url"]
                last_msg_id = max(last_msg_id, message_id)
                continue

            caption = img.get("caption") or f"From @{ch.username}"
            title = caption[:120] if caption else f"Image from @{ch.username}"
            desc = caption if len(caption) > 120 else None

            if is_spam_or_ad(title, desc):
                last_msg_id = max(last_msg_id, message_id)
                continue

            cdn = img.get("cdn_url")          # direct CDN URL (HTML scrape path)
            thumb = img.get("thumbnail_data_uri")  # tiny base64 (Telethon fallback)

            media_cat_id = classify_media(
                title=title,
                description=desc,
                channel_category_id=ch.category_id,
                channel_username=ch.username,
                channel_title=ch.title,
                categories=cats,
            )

            # CDN URL acts as both thumbnail and full-size image.
            # If we have a CDN URL, use it as thumbnail too so the feed card
            # shows the real image immediately — no proxy, no Telethon download.
            media = Media(
                telegram_file_id=str(message_id),
                telegram_message_id=message_id,
                telegram_channel_id=telegram_channel_id,
                channel_type=ChannelType.public,
                category_id=media_cat_id,
                title=title,
                description=desc,
                file_type=FileType.image,
                mime_type=img["mime_type"],
                file_size=0,
                width=img["width"],
                height=img["height"],
                thumbnail=cdn or thumb,   # CDN URL preferred; base64 as fallback
                cdn_url=cdn,              # stored separately for redirect logic
                owner_id=owner_id,
                source_channel_id=channel_id,
            )
            db.add(media)
            media_by_message[message_id] = media
            imported += 1
            last_msg_id = max(last_msg_id, message_id)

        await db.flush()
        real_count = (
            await db.execute(
                select(func.count(Media.id)).where(
                    Media.source_channel_id == channel_id,
                    Media.is_deleted == False,  # noqa: E712
                )
            )
        ).scalar() or 0
        ch.sync_from_id = last_msg_id
        ch.image_count = real_count
        ch.last_synced_at = datetime.now(timezone.utc)

        await db.commit()
        log.info(
            "Channel sync @%s: imported %d images (%d with direct CDN URLs)",
            ch.username, imported,
            sum(1 for img in images if img.get("cdn_url")),
        )
        return True
