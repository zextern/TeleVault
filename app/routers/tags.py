from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_optional_user, require_admin
from app.database import get_db
from app.models.media import Category, Media, MediaTag, Tag
from app.models.user import User
from app.services.media_access import visible_media

tags_router = APIRouter(prefix="/tags")
categories_router = APIRouter(prefix="/categories")


def _slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ── Tags ───────────────────────────────────────────────────────────────────────

def public_tags_query():
    return (
        select(Tag.id, Tag.name, Tag.slug, func.count(Media.id).label("media_count"))
        .join(MediaTag, MediaTag.tag_id == Tag.id)
        .join(Media, Media.id == MediaTag.media_id)
        .where(visible_media())
        .group_by(Tag.id, Tag.name, Tag.slug)
        .order_by(func.count(Media.id).desc(), Tag.id)
    )


@tags_router.get("")
async def list_tags(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    q = public_tags_query()
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    tags = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).all()
    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [{"id": t.id, "name": t.name, "slug": t.slug, "count": t.media_count}
                  for t in tags],
    }


@tags_router.get("/{slug}")
async def get_tag(
    slug: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    tag = (
        await db.execute(select(Tag).where(Tag.slug == slug))
    ).scalar_one_or_none()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found.")

    q = (
        select(Media)
        .join(MediaTag, MediaTag.media_id == Media.id)
        .where(MediaTag.tag_id == tag.id, visible_media(current_user))
        .order_by(Media.created_at.desc())
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    if not total:
        raise HTTPException(status_code=404, detail="Tag not found.")
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()

    return {
        "tag": {"id": tag.id, "name": tag.name, "slug": tag.slug, "count": total},
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [{"id": m.id, "title": m.title, "thumbnail": m.preview_url,
                   "file_type": str(m.file_type)} for m in items],
    }


@tags_router.delete("/{tag_id}", status_code=204)
async def delete_tag(
    tag_id: int,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    tag = await db.get(Tag, tag_id)
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found.")
    await db.delete(tag)


# ── Categories ─────────────────────────────────────────────────────────────────

@categories_router.get("")
async def list_categories(db: AsyncSession = Depends(get_db)):
    q = (
        select(
            Category.id,
            Category.name,
            Category.slug,
            Category.description,
            Category.icon,
            func.count(Media.id).label("media_count"),
        )
        .outerjoin(Media, (Media.category_id == Category.id) & visible_media())
        .group_by(Category.id)
        .order_by(Category.name.asc())
    )
    rows = (await db.execute(q)).all()
    return [
        {"id": r.id, "name": r.name, "slug": r.slug, "description": r.description,
         "icon": r.icon, "media_count": r.media_count}
        for r in rows
    ]


@categories_router.get("/{slug}")
async def get_category(
    slug: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    cat = (
        await db.execute(select(Category).where(Category.slug == slug))
    ).scalar_one_or_none()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")

    q = (
        select(Media)
        .where(Media.category_id == cat.id, visible_media())
        .order_by(Media.created_at.desc())
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()

    return {
        "category": {"id": cat.id, "name": cat.name, "slug": cat.slug,
                     "description": cat.description, "icon": cat.icon},
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [{"id": m.id, "title": m.title, "thumbnail": m.preview_url,
                   "file_type": str(m.file_type)} for m in items],
    }


@categories_router.post("", status_code=201)
async def create_category(
    payload: dict,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name required.")
    slug = _slugify(name)
    dup = (
        await db.execute(select(Category).where((Category.slug == slug) | (Category.name == name)))
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=409, detail="Category already exists.")
    cat = Category(
        name=name,
        slug=slug,
        description=(payload.get("description") or "").strip() or None,
        icon=(payload.get("icon") or "").strip() or None,
    )
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "slug": cat.slug, "icon": cat.icon, "description": cat.description}


@categories_router.put("/{cat_id}")
async def update_category(
    cat_id: int,
    payload: dict,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    cat = await db.get(Category, cat_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")
    if "name" in payload and (payload["name"] or "").strip():
        cat.name = payload["name"].strip()
        cat.slug = _slugify(cat.name)
    if "description" in payload:
        cat.description = (payload["description"] or "").strip() or None
    if "icon" in payload:
        cat.icon = (payload["icon"] or "").strip() or None
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return {"id": cat.id, "name": cat.name, "slug": cat.slug, "icon": cat.icon, "description": cat.description}


@categories_router.delete("/{cat_id}", status_code=204)
async def delete_category(
    cat_id: int,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    cat = await db.get(Category, cat_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")
    await db.delete(cat)
    await db.commit()
