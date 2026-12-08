from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.media import ChannelType, Media
from app.models.user import User, UserRole


def visible_media(viewer: User | None = None) -> ColumnElement[bool]:
    """Filter active media by the same owner/admin policy as direct reads."""
    active = Media.is_deleted.is_(False)
    public = Media.channel_type == ChannelType.public
    if viewer is None:
        return active & public
    if viewer.role == UserRole.admin:
        return active
    return active & or_(public, Media.owner_id == viewer.id)


def ensure_media_access(media: Media, viewer: User | None) -> None:
    if media.channel_type == ChannelType.public:
        return
    if viewer is None or (media.owner_id != viewer.id and viewer.role != UserRole.admin):
        raise HTTPException(status_code=403, detail="Private media requires owner authorization.")


async def get_accessible_media(db: AsyncSession, media_id: int, viewer: User | None) -> Media:
    media = await db.get(Media, media_id)
    if media is None or media.is_deleted:
        raise HTTPException(status_code=404, detail="Media not found.")
    ensure_media_access(media, viewer)
    return media
