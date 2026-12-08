from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_user, get_optional_user
from app.database import get_db
from app.models.media import Media
from app.models.user import Follow, User
from app.schemas.user import FollowStatus, UserPublic
from app.services.media_access import visible_media

router = APIRouter(prefix="/users", tags=["users"])


async def _get_user_by_username(username: str, db: AsyncSession) -> User:
    result = await db.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


@router.get("/{username}", response_model=UserPublic)
async def get_profile(username: str, db: AsyncSession = Depends(get_db)):
    return await _get_user_by_username(username, db)


@router.get("/{username}/media")
async def get_user_media(
    username: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    user = await _get_user_by_username(username, db)

    q = (
        select(Media)
        .where(Media.owner_id == user.id, visible_media(current_user))
        .order_by(Media.created_at.desc())
    )

    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    items = (
        await db.execute(q.offset((page - 1) * per_page).limit(per_page))
    ).scalars().all()

    return {
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": (total + per_page - 1) // per_page,
        "items": [_media_card(m) for m in items],
    }


@router.post("/{username}/follow", response_model=FollowStatus)
async def follow_user(
    username: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target = await _get_user_by_username(username, db)
    if target.id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot follow yourself.")

    existing = await db.execute(
        select(Follow).where(
            Follow.follower_id == current_user.id,
            Follow.following_id == target.id,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Already following.")

    follow = Follow(follower_id=current_user.id, following_id=target.id)
    db.add(follow)
    target.follower_count = (target.follower_count or 0) + 1
    current_user.following_count = (current_user.following_count or 0) + 1
    db.add(target)
    db.add(current_user)
    await db.flush()
    return FollowStatus(following=True, follower_count=target.follower_count)


@router.delete("/{username}/follow", response_model=FollowStatus)
async def unfollow_user(
    username: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target = await _get_user_by_username(username, db)
    result = await db.execute(
        select(Follow).where(
            Follow.follower_id == current_user.id,
            Follow.following_id == target.id,
        )
    )
    follow = result.scalar_one_or_none()
    if not follow:
        raise HTTPException(status_code=404, detail="Not following.")

    await db.delete(follow)
    target.follower_count = max(0, (target.follower_count or 1) - 1)
    current_user.following_count = max(0, (current_user.following_count or 1) - 1)
    db.add(target)
    db.add(current_user)
    await db.flush()
    return FollowStatus(following=False, follower_count=target.follower_count)


@router.get("/{username}/followers")
async def get_followers(
    username: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    target = await _get_user_by_username(username, db)
    q = (
        select(User)
        .join(Follow, Follow.follower_id == User.id)
        .where(Follow.following_id == target.id)
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    users = (
        await db.execute(q.offset((page - 1) * per_page).limit(per_page))
    ).scalars().all()
    return {"total": total, "page": page, "per_page": per_page,
            "items": [UserPublic.model_validate(u) for u in users]}


@router.get("/{username}/following")
async def get_following(
    username: str,
    page: int = Query(1, ge=1),
    per_page: int = Query(24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    target = await _get_user_by_username(username, db)
    q = (
        select(User)
        .join(Follow, Follow.following_id == User.id)
        .where(Follow.follower_id == target.id)
    )
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    users = (
        await db.execute(q.offset((page - 1) * per_page).limit(per_page))
    ).scalars().all()
    return {"total": total, "page": page, "per_page": per_page,
            "items": [UserPublic.model_validate(u) for u in users]}


def _media_card(m: Media) -> dict:
    return {
        "id": m.id,
        "title": m.title,
        "file_type": m.file_type,
        "thumbnail": m.preview_url,
        "width": m.width,
        "height": m.height,
        "like_count": m.like_count,
        "view_count": m.view_count,
        "created_at": m.created_at.isoformat(),
    }
