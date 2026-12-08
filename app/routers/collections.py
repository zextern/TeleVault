from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user, get_optional_user
from app.database import get_db
from app.models.collection import Collection, CollectionItem
from app.models.media import Media
from app.models.user import User, UserRole
from app.schemas.collection import (
    CollectionCreate,
    CollectionItemAdd,
    CollectionOut,
    CollectionReorder,
    CollectionUpdate,
)
from app.services.media_access import get_accessible_media, visible_media

router = APIRouter(prefix="/collections", tags=["collections"])


async def _get_collection(cid: int, db: AsyncSession) -> Collection:
    result = await db.execute(select(Collection).where(Collection.id == cid))
    col = result.scalar_one_or_none()
    if not col:
        raise HTTPException(status_code=404, detail="Collection not found.")
    return col


async def _readable_collection(cid: int, db: AsyncSession, viewer: User | None) -> Collection:
    col = await _get_collection(cid, db)
    if not col.is_public and (viewer is None or (viewer.id != col.owner_id and viewer.role != UserRole.admin)):
        raise HTTPException(status_code=404, detail="Collection not found.")
    return col


def _collection_media(collection_id: int, viewer: User | None):
    return (
        select(Media)
        .join(CollectionItem, CollectionItem.media_id == Media.id)
        .where(CollectionItem.collection_id == collection_id, visible_media(viewer))
    )


@router.post("", response_model=CollectionOut, status_code=201)
async def create_collection(
    payload: CollectionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    col = Collection(
        owner_id=current_user.id,
        title=payload.title,
        description=payload.description,
        is_public=payload.is_public,
    )
    db.add(col)
    await db.flush()
    await db.refresh(col)
    return CollectionOut.model_validate(col)


@router.get("/me")
async def my_collections(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q = (
        select(Collection)
        .where(Collection.owner_id == current_user.id)
        .order_by(Collection.updated_at.desc())
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()
    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [CollectionOut.model_validate(c) for c in items],
    }


@router.get("/{collection_id}", response_model=CollectionOut)
async def get_collection(
    collection_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    col = await _readable_collection(collection_id, db, current_user)
    media = _collection_media(collection_id, current_user)
    count = await db.scalar(select(func.count()).select_from(media.subquery()))
    return CollectionOut.model_validate(col).model_copy(update={"item_count": count})


@router.put("/{collection_id}", response_model=CollectionOut)
async def update_collection(
    collection_id: int,
    payload: CollectionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    col = await _get_collection(collection_id, db)
    if col.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your collection.")
    if payload.title is not None:
        col.title = payload.title
    if payload.description is not None:
        col.description = payload.description
    if payload.is_public is not None:
        col.is_public = payload.is_public
    db.add(col)
    await db.flush()
    await db.refresh(col)
    return CollectionOut.model_validate(col)


@router.delete("/{collection_id}", status_code=204)
async def delete_collection(
    collection_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    col = await _get_collection(collection_id, db)
    if col.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your collection.")
    await db.delete(col)


@router.post("/{collection_id}/items", status_code=201)
async def add_item(
    collection_id: int,
    payload: CollectionItemAdd,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    col = await _get_collection(collection_id, db)
    if col.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your collection.")

    await get_accessible_media(db, payload.media_id, current_user)
    existing = (
        await db.execute(
            select(CollectionItem).where(
                CollectionItem.collection_id == collection_id,
                CollectionItem.media_id == payload.media_id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Already in collection.")

    position = col.item_count
    db.add(CollectionItem(
        collection_id=collection_id,
        media_id=payload.media_id,
        position=position,
    ))
    col.item_count = (col.item_count or 0) + 1
    db.add(col)
    return {"added": True}


@router.delete("/{collection_id}/items/{media_id}", status_code=204)
async def remove_item(
    collection_id: int,
    media_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    col = await _get_collection(collection_id, db)
    if col.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your collection.")

    item = (
        await db.execute(
            select(CollectionItem).where(
                CollectionItem.collection_id == collection_id,
                CollectionItem.media_id == media_id,
            )
        )
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Item not in collection.")

    await db.delete(item)
    col.item_count = max(0, (col.item_count or 1) - 1)
    db.add(col)


@router.put("/{collection_id}/items/reorder")
async def reorder_items(
    collection_id: int,
    payload: CollectionReorder,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    col = await _get_collection(collection_id, db)
    if col.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your collection.")

    for idx, media_id in enumerate(payload.media_ids):
        item = (
            await db.execute(
                select(CollectionItem).where(
                    CollectionItem.collection_id == collection_id,
                    CollectionItem.media_id == media_id,
                )
            )
        ).scalar_one_or_none()
        if item:
            item.position = idx
            db.add(item)

    return {"reordered": True}


@router.get("/{collection_id}/items")
async def get_collection_items(
    collection_id: int,
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    col = await _readable_collection(collection_id, db, current_user)
    q = _collection_media(collection_id, current_user).order_by(CollectionItem.position.asc())
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()
    return {
        "collection": CollectionOut.model_validate(col).model_copy(update={"item_count": total}),
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [_card(m) for m in items],
    }


def _card(m: Media) -> dict:
    return {
        "id": m.id,
        "title": m.title,
        "file_type": str(m.file_type),
        "thumbnail": m.preview_url,
        "like_count": m.like_count,
        "created_at": m.created_at.isoformat(),
    }
