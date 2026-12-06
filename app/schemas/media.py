from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class TagOut(BaseModel):
    id: int
    name: str
    slug: str
    media_count: int

    model_config = {"from_attributes": True}


class CategoryOut(BaseModel):
    id: int
    name: str
    slug: str
    description: str | None
    icon: str | None
    media_count: int

    model_config = {"from_attributes": True}


class MediaUpload(BaseModel):
    title: str = Field(..., min_length=1, max_length=256)
    description: str | None = Field(None, max_length=2000)
    category_id: int | None = None
    tags: list[str] = Field(default_factory=list)


class MediaUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=256)
    description: str | None = Field(None, max_length=2000)
    category_id: int | None = None
    tags: list[str] | None = None


class OwnerBrief(BaseModel):
    id: int
    username: str
    avatar: str | None
    tier: str

    model_config = {"from_attributes": True}


class MediaOut(BaseModel):
    id: int
    telegram_file_id: str
    telegram_message_id: int
    telegram_channel_id: int
    channel_type: str
    title: str
    description: str | None
    file_type: str
    mime_type: str | None
    file_size: int
    thumbnail: str | None
    width: int | None
    height: int | None
    duration: float | None
    view_count: int
    like_count: int
    bookmark_count: int
    comment_count: int
    is_deleted: bool
    created_at: datetime
    updated_at: datetime
    owner: OwnerBrief
    category: CategoryOut | None
    tags: list[TagOut]

    model_config = {"from_attributes": True}


class MediaCard(BaseModel):
    """Lightweight card shape for feed/grid views."""
    id: int
    title: str
    file_type: str
    thumbnail: str | None
    width: int | None
    height: int | None
    like_count: int
    view_count: int
    created_at: datetime
    owner: OwnerBrief
    tags: list[TagOut]

    model_config = {"from_attributes": True}


class CommentCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)
    parent_id: int | None = None


class CommentOut(BaseModel):
    id: int
    user_id: int
    media_id: int
    parent_id: int | None
    content: str
    is_deleted: bool
    created_at: datetime
    username: str
    avatar: str | None

    model_config = {"from_attributes": True}


class ReportCreate(BaseModel):
    reason: str = Field(..., min_length=10, max_length=512)


class BulkAction(BaseModel):
    media_ids: list[int] = Field(..., min_length=1)
    action: str  # "delete" | "add_tag" | "remove_tag" | "move_folder"
    value: str | None = None  # tag name or folder_id


class PaginatedResponse(BaseModel):
    items: list
    total: int
    page: int
    per_page: int
    pages: int
