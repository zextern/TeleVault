from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator


class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserUpdate(BaseModel):
    username: str | None = Field(None, min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    bio: str | None = Field(None, max_length=500)


class UserPublic(BaseModel):
    id: int
    username: str
    avatar: str | None
    bio: str | None
    role: str
    tier: str
    follower_count: int
    following_count: int
    upload_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class UserMe(UserPublic):
    email: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic


class FollowStatus(BaseModel):
    following: bool
    follower_count: int
