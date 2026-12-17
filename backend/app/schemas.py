"""Pydantic schemas for user, account, and balance endpoints."""

import re
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal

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


class SnapshotSource(StrEnum):
    """Where a balance snapshot came from."""

    MANUAL = "manual"
    IMPORT = "import"


class BalanceSnapshotCreate(BaseModel):
    """Fields accepted when a user records a manual balance snapshot.

    ``import`` is reserved for the future CSV import flow, so a manual create
    only accepts ``manual`` and rejects anything else with a 422.
    """

    as_of_date: date
    balance_cents: int
    source: Literal["manual"] = "manual"

    @field_validator("as_of_date")
    @classmethod
    def validate_as_of_date(cls, value: date) -> date:
        if not date(1900, 1, 1) <= value <= date(2100, 12, 31):
            raise ValueError("as_of_date must be between 1900-01-01 and 2100-12-31")
        return value


class BalanceSnapshotRead(BaseModel):
    """Public representation of a balance snapshot."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    as_of_date: date
    balance_cents: int
    source: SnapshotSource
    created_at: datetime


class CurrentBalance(BaseModel):
    """Derived current balance for one account.

    Every field is ``null`` when the account has no balance data yet, so
    clients can tell "unknown" apart from a genuine zero balance. The balance is
    never stored; it is derived from the newest snapshot (and, later, imported
    transactions).
    """

    balance_cents: int | None
    as_of_date: date | None
    source: SnapshotSource | None


class AccountBalance(CurrentBalance):
    """One account's identity plus its derived current balance."""

    id: int
    name: str
    type: AccountType
    is_active: bool


class BalancesSummary(BaseModel):
    """Current balances for every account plus their combined total.

    Accounts without a balance contribute nothing to
    ``combined_balance_cents`` rather than an invented zero.
    """

    accounts: list[AccountBalance]
    combined_balance_cents: int
