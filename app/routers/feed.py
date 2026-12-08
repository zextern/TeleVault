from __future__ import annotations

import hashlib
import time

from fastapi import APIRouter, Depends, Query
from sqlalchemy import BigInteger, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_optional_user
from app.database import get_db
from app.models.channel import TelegramChannel
from app.models.media import Category, ChannelType, FileType, Media
from app.models.user import Follow, User

router = APIRouter(prefix="/feed", tags=["feed"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ft(val) -> str:
    s = str(val)
    return s.split(".")[-1] if "." in s else s


def _card(m: Media, ch_username: str | None = None) -> dict:
    ft = _ft(m.file_type)
    owner = m.owner

    # Build Telegram message URL
    tg_url = None
    if ch_username and m.telegram_message_id:
        tg_url = f"https://t.me/{ch_username}/{m.telegram_message_id}"

    stream_url = f"/api/media/{m.id}/download"
    card_url = m.preview_url or stream_url

    return {
        "id": m.id,
        "title": m.title,
        "file_type": ft,
        "thumbnail": m.preview_url,
        "card_url": card_url,
        "stream_url": stream_url,
        "telegram_url": tg_url,
        "width": m.width,
        "height": m.height,
        "like_count": m.like_count or 0,
        "view_count": m.view_count or 0,
        "channel_type": _ft(m.channel_type),
        "source_channel_id": m.source_channel_id,
        "source_username": ch_username,
        "is_nsfw": bool(m.category and m.category.slug == "adult"),
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "owner": {
            "id": owner.id,
            "username": owner.username,
            "avatar": owner.avatar,
            "tier": str(owner.tier).split(".")[-1] if owner.tier else "free",
        } if owner else None,
    }


def _base_q(channel_id: int | None = None, category_id: int | None = None, category_slug: str | None = None):
    q = select(Media).where(
        Media.is_deleted == False,        # noqa: E712
        Media.channel_type == ChannelType.public,
        Media.file_type == FileType.image,
    )
    if channel_id:
        q = q.where(Media.source_channel_id == channel_id)
    if category_id:
        q = q.where(Media.category_id == category_id)
    elif category_slug:
        q = q.join(Category, Media.category_id == Category.id).where(Category.slug == category_slug)
    else:
        adult = select(Category.id).where(Category.slug == "adult")
        q = q.where(or_(Media.category_id.is_(None), Media.category_id.not_in(adult)))
    return q


def _daily_seed() -> int:
    """Returns a seed that changes once per day — stable within a session."""
    return int(hashlib.md5(str(int(time.time()) // 86400).encode()).hexdigest(), 16) % 999983


async def _fast_paginate(q, page: int, per_page: int, db: AsyncSession, shuffle_seed: int | None = None) -> dict:
    """
    Fast paginate — avoids expensive COUNT(*) by fetching per_page+1 items.
    Also loads channel usernames in one extra query for Telegram link generation.
    """
    q_with_owner = q.options(selectinload(Media.owner), selectinload(Media.category))

    if shuffle_seed is not None:
        multiplier = shuffle_seed % 999982 + 1
        shuffle_key = (cast(Media.id, BigInteger) * multiplier) % 999983
        # Take one photo from each source before taking its second photo.
        source_rank = func.row_number().over(
            partition_by=Media.source_channel_id, order_by=(shuffle_key, Media.id)
        )
        q_with_owner = q_with_owner.order_by(source_rank, shuffle_key, Media.id)

    rows = (
        await db.execute(
            q_with_owner
            .offset((page - 1) * per_page)
            .limit(per_page + 1)
        )
    ).scalars().all()

    has_next = len(rows) > per_page
    items = rows[:per_page]

    # Batch-load channel usernames for Telegram URL construction
    channel_ids = list({m.source_channel_id for m in items if m.source_channel_id})
    ch_map: dict[int, str] = {}
    if channel_ids:
        ch_rows = (
            await db.execute(
                select(TelegramChannel.id, TelegramChannel.username)
                .where(TelegramChannel.id.in_(channel_ids))
            )
        ).all()
        ch_map = {row[0]: row[1] for row in ch_rows}

    return {
        "page": page,
        "per_page": per_page,
        "has_next": has_next,
        "items": [_card(m, ch_map.get(m.source_channel_id)) for m in items],
    }


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/latest")
async def latest(
    page: int = Query(1, ge=1),
    per_page: int = Query(60, ge=1, le=200),
    channel_id: int | None = Query(None),
    seed: int | None = Query(None),
    category_id: int | None = Query(None),
    category: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Randomised feed — fresh shuffle every session via client seed."""
    shuffle = seed if seed is not None else _daily_seed()
    q = _base_q(channel_id, category_id=category_id, category_slug=category)
    return await _fast_paginate(q, page, per_page, db, shuffle_seed=shuffle)


@router.get("/trending")
async def trending(
    page: int = Query(1, ge=1),
    per_page: int = Query(60, ge=1, le=200),
    channel_id: int | None = Query(None),
    category_id: int | None = Query(None),
    category: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    q = _base_q(channel_id, category_id=category_id, category_slug=category).order_by(
        Media.trending_score.desc(), Media.created_at.desc()
    )
    return await _fast_paginate(q, page, per_page, db)


@router.get("/popular")
async def popular(
    page: int = Query(1, ge=1),
    per_page: int = Query(60, ge=1, le=200),
    channel_id: int | None = Query(None),
    category_id: int | None = Query(None),
    category: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    q = _base_q(channel_id, category_id=category_id, category_slug=category).order_by(
        Media.like_count.desc(), Media.view_count.desc()
    )
    return await _fast_paginate(q, page, per_page, db)


@router.get("/following")
async def following_feed(
    page: int = Query(1, ge=1),
    per_page: int = Query(60, ge=1, le=200),
    channel_id: int | None = Query(None),
    category_id: int | None = Query(None),
    category: str | None = Query(None),
    current_user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    if not current_user:
        shuffle = _daily_seed()
        return await _fast_paginate(_base_q(channel_id, category_id=category_id, category_slug=category), page, per_page, db, shuffle_seed=shuffle)

    following_ids = (
        await db.execute(
            select(Follow.following_id).where(Follow.follower_id == current_user.id)
        )
    ).scalars().all()

    if not following_ids:
        return {"page": page, "per_page": per_page, "has_next": False, "items": []}

    q = (
        _base_q(channel_id, category_id=category_id, category_slug=category)
        .where(Media.owner_id.in_(following_ids))
        .order_by(Media.created_at.desc())
    )
    return await _fast_paginate(q, page, per_page, db)
