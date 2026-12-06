from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class CollectionCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=256)
    description: str | None = Field(None, max_length=2000)
    is_public: bool = True


class CollectionUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=256)
    description: str | None = Field(None, max_length=2000)
    is_public: bool | None = None


class CollectionOut(BaseModel):
    id: int
    owner_id: int
    title: str
    description: str | None
    cover_image: str | None
    is_public: bool
    item_count: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CollectionItemAdd(BaseModel):
    media_id: int


class CollectionReorder(BaseModel):
    media_ids: list[int]  # ordered list


class FolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    parent_id: int | None = None


class FolderUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=256)
    parent_id: int | None = None


class FolderOut(BaseModel):
    id: int
    owner_id: int
    name: str
    parent_id: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


class FolderMoveItems(BaseModel):
    media_ids: list[int]
    target_folder_id: int
