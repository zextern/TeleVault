from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.models.collection import Folder, FolderItem
from app.models.media import Media
from app.models.user import User, UserRole
from app.schemas.collection import FolderCreate, FolderOut
from app.services.media_access import get_accessible_media, visible_media

router = APIRouter(prefix="/folders", tags=["folders"])


async def _get_folder(fid: int, db: AsyncSession) -> Folder:
    result = await db.execute(select(Folder).where(Folder.id == fid))
    folder = result.scalar_one_or_none()
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found.")
    return folder


@router.post("", response_model=FolderOut, status_code=201)
async def create_folder(
    payload: FolderCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    folder = Folder(
        owner_id=current_user.id,
        name=payload.name,
        parent_id=payload.parent_id,
    )
    db.add(folder)
    await db.flush()
    await db.refresh(folder)
    return FolderOut.model_validate(folder)


@router.get("/me")
async def my_folders(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q = (
        select(Folder)
        .where(Folder.owner_id == current_user.id)
        .order_by(Folder.name.asc())
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()
    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [FolderOut.model_validate(f) for f in items],
    }






@router.post("/{folder_id}/items", status_code=201)
async def add_to_folder(
    folder_id: int,
    media_ids: list[int],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    folder = await _get_folder(folder_id, db)
    if folder.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your folder.")
    added = 0
    for mid in dict.fromkeys(media_ids):
        await get_accessible_media(db, mid, current_user)
        existing = (
            await db.execute(
                select(FolderItem).where(
                    FolderItem.folder_id == folder_id, FolderItem.media_id == mid
                )
            )
        ).scalar_one_or_none()
        if not existing:
            db.add(FolderItem(folder_id=folder_id, media_id=mid))
            added += 1
    return {"added": added}


@router.delete("/{folder_id}/items/{media_id}", status_code=204)
async def remove_from_folder(
    folder_id: int,
    media_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    folder = await _get_folder(folder_id, db)
    if folder.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your folder.")
    item = (
        await db.execute(
            select(FolderItem).where(
                FolderItem.folder_id == folder_id, FolderItem.media_id == media_id
            )
        )
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Item not in folder.")
    await db.delete(item)



@router.get("/{folder_id}/items")
async def get_folder_items(
    folder_id: int,
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    folder = await _get_folder(folder_id, db)
    if folder.owner_id != current_user.id and current_user.role != UserRole.admin:
        raise HTTPException(status_code=404, detail="Folder not found.")
    q = (
        select(Media)
        .join(FolderItem, FolderItem.media_id == Media.id)
        .where(FolderItem.folder_id == folder_id, visible_media(current_user))
        .order_by(FolderItem.added_at.desc())
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    items = (await db.execute(q.offset((page - 1) * per_page).limit(per_page))).scalars().all()
    return {
        "folder": FolderOut.model_validate(folder),
        "total": total,
        "page": page,
        "per_page": per_page,
        "items": [{"id": m.id, "title": m.title, "thumbnail": m.preview_url,
                   "file_type": str(m.file_type)} for m in items],
    }
