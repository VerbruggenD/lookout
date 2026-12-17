"""Pydantic schemas for user endpoints."""

from fastapi_users import schemas


class UserRead(schemas.BaseUser[int]):
    """Public representation of a user account."""


class UserCreate(schemas.BaseUserCreate):
    """Fields accepted when an administrator creates an account."""


class UserUpdate(schemas.BaseUserUpdate):
    """Fields a user or administrator may update on an account."""
