from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.media import Category, ChannelType, FileType, Media, MediaTag, Tag
from app.routers.tags import public_tags_query
from app.models.user import User

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
async def search(
    q: str | None = Query(None, description="Full text search"),
    category: str | None = Query(None, description="Category slug"),
    tags: str | None = Query(None, description="Comma-separated tag slugs"),
    uploader: str | None = Query(None, description="Username"),
    file_type: str | None = Query(None, description="image|video|gif|pdf|zip|document|audio"),
    sort: str = Query("latest", description="latest|popular|trending"),
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Media).where(Media.is_deleted == False, Media.channel_type == ChannelType.public)  # noqa: E712

    # Full-text (title + description LIKE)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Media.title.ilike(pattern),
                Media.description.ilike(pattern),
            )
        )

    # Category filter
    if category:
        cat = (
            await db.execute(select(Category).where(Category.slug == category))
        ).scalar_one_or_none()
        if cat:
            stmt = stmt.where(Media.category_id == cat.id)

    # Tag filter (AND logic — must have ALL specified tags)
    if tags:
        tag_slugs = [t.strip() for t in tags.split(",") if t.strip()]
        for slug in tag_slugs:
            tag = (
                await db.execute(select(Tag).where(Tag.slug == slug))
            ).scalar_one_or_none()
            if tag:
                stmt = stmt.where(
                    Media.id.in_(
                        select(MediaTag.media_id).where(MediaTag.tag_id == tag.id)
                    )
                )

    # Uploader filter
    if uploader:
        user = (
            await db.execute(select(User).where(User.username == uploader))
        ).scalar_one_or_none()
        if user:
            stmt = stmt.where(Media.owner_id == user.id)
        else:
            return {"total": 0, "page": page, "per_page": per_page, "pages": 0, "items": []}

    # File type filter
    if file_type:
        try:
            ft = FileType(file_type)
            stmt = stmt.where(Media.file_type == ft)
        except ValueError:
            pass

    # Sort
    if sort == "popular":
        stmt = stmt.order_by(Media.like_count.desc())
    elif sort == "trending":
        stmt = stmt.order_by(Media.trending_score.desc())
    else:
        stmt = stmt.order_by(Media.created_at.desc())

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    items = (
        await db.execute(stmt.offset((page - 1) * per_page).limit(per_page))
    ).scalars().all()

    return {
        "query": q,
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": (total + per_page - 1) // per_page,
        "items": [_card(m) for m in items],
    }


@router.get("/tags/autocomplete")
async def tag_autocomplete(
    q: str = Query(..., min_length=1),
    db: AsyncSession = Depends(get_db),
):
    tags = (
        await db.execute(
            public_tags_query()
            .where(Tag.name.ilike(f"%{q}%"))
            .limit(10)
        )
    ).all()
    return [{"id": t.id, "name": t.name, "slug": t.slug, "count": t.media_count} for t in tags]


def _card(m: Media) -> dict:
    return {
        "id": m.id,
        "title": m.title,
        "file_type": str(m.file_type),
        "thumbnail": m.preview_url,
        "width": m.width,
        "height": m.height,
        "like_count": m.like_count,
        "view_count": m.view_count,
        "created_at": m.created_at.isoformat(),
        "owner_id": m.owner_id,
    }
