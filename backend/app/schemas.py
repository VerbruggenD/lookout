"""Pydantic schemas for user and account endpoints."""

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from fastapi_users import schemas
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator


class UserRead(schemas.BaseUser[int]):
    """Public representation of a user account."""


class UserCreate(schemas.BaseUserCreate):
    """Fields accepted when an administrator creates an account."""


class UserUpdate(schemas.BaseUserUpdate):
    """Fields a user or administrator may update on an account."""


class AccountType(StrEnum):
    """Supported real-account types."""

    CHECKING = "checking"
    SAVINGS = "savings"


AccountName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


def _normalize_iban(value: str) -> str:
    normalized = "".join(value.split()).upper()
    if not normalized:
        raise ValueError("IBAN must not be empty")
    if not re.fullmatch(r"[A-Z0-9]{15,34}", normalized):
        raise ValueError("IBAN must be 15 to 34 letters and digits, without spaces")
    return normalized


def _normalize_currency(value: str) -> str:
    normalized = value.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", normalized):
        raise ValueError("Currency must be a 3-letter ISO code")
    return normalized


class AccountCreate(BaseModel):
    """Fields accepted when an administrator creates a real account."""

    name: AccountName
    type: AccountType
    iban: str
    currency: str = "EUR"
    is_active: bool = True

    @field_validator("iban")
    @classmethod
    def validate_iban(cls, value: str) -> str:
        return _normalize_iban(value)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        return _normalize_currency(value)


class AccountUpdate(BaseModel):
    """Fields an administrator may change on a real account."""

    name: AccountName | None = None
    type: AccountType | None = None
    iban: str | None = None
    currency: str | None = None
    is_active: bool | None = None

    @field_validator("name", "type", "iban", "currency", "is_active", mode="before")
    @classmethod
    def reject_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Field must not be null")
        return value

    @field_validator("iban")
    @classmethod
    def validate_iban(cls, value: str) -> str:
        return _normalize_iban(value)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        return _normalize_currency(value)


class AccountRead(BaseModel):
    """Public representation of a real account."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: AccountType
    iban: str
    currency: str
    is_active: bool
    created_at: datetime
