"""Pydantic schemas for user, account, balance, forecast-item, agenda, and projection endpoints."""

import datetime as dt
import re
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal

from fastapi_users import schemas
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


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


class VirtualAccountKind(StrEnum):
    SAVINGS = "savings"
    SPENDING = "spending"


VirtualAccountName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]


class VirtualAccountCreate(BaseModel):
    backing_account_id: int
    name: VirtualAccountName
    kind: VirtualAccountKind
    is_active: bool = True


class VirtualAccountUpdate(BaseModel):
    backing_account_id: int | None = None
    name: VirtualAccountName | None = None
    kind: VirtualAccountKind | None = None
    is_active: bool | None = None


class VirtualAccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    backing_account_id: int
    name: str
    kind: VirtualAccountKind
    is_active: bool
    created_at: datetime


class VirtualAccountBalance(BaseModel):
    """Current pot balance derived from its allocation ledger."""

    balance_cents: int


class PotAllocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    virtual_account_id: int = Field(gt=0)
    date: date
    amount_cents: int = Field(gt=0)
    kind: Literal["allocate", "release"]
    note: str | None = None


class PotAllocationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    virtual_account_id: int
    date: date
    amount_cents: int
    kind: Literal["allocate", "release"]
    note: str | None
    created_at: datetime


class AllocationRuleCreate(BaseModel):
    """A planned allocation; fixed values are cents and percentages are basis points."""

    model_config = ConfigDict(extra="forbid")
    scenario_id: int = Field(gt=0)
    virtual_account_id: int = Field(gt=0)
    source_item_id: int = Field(gt=0)
    mode: Literal["fixed", "percent"]
    value: int = Field(gt=0)
    start_date: date
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_value(self) -> "AllocationRuleCreate":
        if self.mode == "percent" and self.value > 10000:
            raise ValueError("percent value must be between 1 and 10000 basis points")
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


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


class ForecastItemKind(StrEnum):
    """The three kinds of planned cash flow."""

    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"


class RecurrenceFrequency(StrEnum):
    """Supported recurrence frequencies."""

    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class RecurrenceRule(BaseModel):
    """Canonical recurrence shape stored in ``forecast_items.recurrence_rule``.

    Unknown keys and wrong types are rejected. ``day_of_month`` is a desired day:
    clamping it to shorter months belongs to the projection engine.
    """

    model_config = ConfigDict(extra="forbid")

    frequency: RecurrenceFrequency
    interval: Annotated[int, Field(strict=True, ge=1)] = 1
    day_of_month: Annotated[int, Field(strict=True, ge=1, le=31)] | None = None

    @model_validator(mode="after")
    def validate_day_of_month(self) -> "RecurrenceRule":
        if self.frequency == RecurrenceFrequency.WEEKLY and self.day_of_month is not None:
            raise ValueError("day_of_month is only allowed for monthly or yearly recurrence")
        return self


ForecastDescription = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]
# The columns are PostgreSQL integer (int4); bound inputs before they reach the DB.
INT32_MAX = 2_147_483_647
PositiveCents = Annotated[int, Field(strict=True, gt=0, le=INT32_MAX)]
NonNegativeDays = Annotated[int, Field(strict=True, ge=0, le=INT32_MAX)]


class ForecastItemFields(BaseModel):
    """Fields shared by create and the merged validation of an update.

    ``account_id``, ``transfer_to_account_id``, dates, amounts and the recurrence
    rule are checked together so a partial update can never leave an item in a
    state that a create would reject. Unknown fields are rejected.
    """

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_names(cls, value: object) -> object:
        if isinstance(value, dict):
            normalized = dict(value)
            if "description" not in normalized and "name" in normalized:
                normalized["description"] = normalized["name"]
                normalized.pop("name", None)
            if "start_date" not in normalized and "date" in normalized:
                normalized["start_date"] = normalized["date"]
                normalized.pop("date", None)
            return normalized
        return value

    account_id: int
    transfer_to_account_id: int | None = None
    kind: ForecastItemKind
    description: ForecastDescription
    amount_cents: PositiveCents
    amount_low_cents: PositiveCents | None = None
    amount_high_cents: PositiveCents | None = None
    slack_days: NonNegativeDays = 0
    start_date: date
    end_date: date | None = None
    recurrence_rule: RecurrenceRule | None = None
    is_confirmed: bool = False

    @model_validator(mode="after")
    def validate_consistency(self) -> "ForecastItemFields":
        if self.kind == ForecastItemKind.TRANSFER:
            if self.transfer_to_account_id is None:
                raise ValueError("transfer_to_account_id is required for transfers")
            if self.transfer_to_account_id == self.account_id:
                raise ValueError("transfer_to_account_id must differ from account_id")
        elif self.transfer_to_account_id is not None:
            raise ValueError("transfer_to_account_id is only allowed for transfers")

        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")

        if (
            self.amount_low_cents is not None
            and self.amount_high_cents is not None
            and self.amount_low_cents > self.amount_high_cents
        ):
            raise ValueError("amount_low_cents must not exceed amount_high_cents")
        if self.amount_low_cents is not None and self.amount_low_cents > self.amount_cents:
            raise ValueError("amount_low_cents must not exceed amount_cents")
        if self.amount_high_cents is not None and self.amount_cents > self.amount_high_cents:
            raise ValueError("amount_cents must not exceed amount_high_cents")
        return self


class ForecastItemCreate(ForecastItemFields):
    """Fields accepted when a user creates a forecast item."""


class ForecastItemUpdate(BaseModel):
    """Partial update; the merged result is validated as a create would be.

    Non-nullable columns reject an explicit ``null``. Nullable columns
    (``transfer_to_account_id``, ``amount_low_cents``, ``amount_high_cents``,
    ``end_date``, ``recurrence_rule``) accept ``null`` to clear them. Unknown
    fields are rejected. When ``recurrence_rule`` is supplied it replaces the
    whole object; it is not merged field by field with the existing rule.
    """

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_names(cls, value: object) -> object:
        if isinstance(value, dict):
            normalized = dict(value)
            if "description" not in normalized and "name" in normalized:
                normalized["description"] = normalized["name"]
                normalized.pop("name", None)
            if "start_date" not in normalized and "date" in normalized:
                normalized["start_date"] = normalized["date"]
                normalized.pop("date", None)
            return normalized
        return value

    account_id: int | None = None
    transfer_to_account_id: int | None = None
    kind: ForecastItemKind | None = None
    description: ForecastDescription | None = None
    amount_cents: PositiveCents | None = None
    amount_low_cents: PositiveCents | None = None
    amount_high_cents: PositiveCents | None = None
    slack_days: NonNegativeDays | None = None
    start_date: date | None = None
    end_date: date | None = None
    recurrence_rule: Annotated[
        RecurrenceRule | None,
        Field(
            description=(
                "Replaces the whole recurrence rule object when provided; it is not "
                "merged field by field. Pass null to make the item one-off."
            )
        ),
    ] = None
    is_confirmed: bool | None = None

    @field_validator(
        "account_id",
        "kind",
        "description",
        "amount_cents",
        "slack_days",
        "start_date",
        "is_confirmed",
        mode="before",
    )
    @classmethod
    def reject_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Field must not be null")
        return value


class ForecastItemRead(BaseModel):
    """Public representation of a forecast item."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    transfer_to_account_id: int | None
    kind: ForecastItemKind
    description: str
    amount_cents: int
    amount_low_cents: int | None
    amount_high_cents: int | None
    slack_days: int
    start_date: date
    end_date: date | None
    recurrence_rule: RecurrenceRule | None
    is_confirmed: bool
    created_at: datetime
    updated_at: datetime


class ProjectionGranularity(StrEnum):
    """Sampling cadence of the projected balance series."""

    DAILY = "daily"
    WEEKLY = "weekly"


class ProjectionExclusionReason(StrEnum):
    """Why a forecast item was left out of the projection."""

    ACCOUNT_BALANCE_UNKNOWN = "account_balance_unknown"
    TRANSFER_SOURCE_BALANCE_UNKNOWN = "transfer_source_balance_unknown"
    TRANSFER_TARGET_BALANCE_UNKNOWN = "transfer_target_balance_unknown"


class ProjectionPointRead(BaseModel):
    """One sampled date and the projected balance on that date."""

    date: date
    balance_cents: int


class ProjectionAccountRead(BaseModel):
    """Projected series and summary figures for one account with a known balance."""

    account_id: int
    name: str
    points: list[ProjectionPointRead]
    min_balance_cents: int
    min_balance_date: date
    first_below_floor_date: date | None


class ProjectionPotRead(BaseModel):
    """Current ledger balance and projected series for one virtual pot."""

    virtual_account_id: int
    name: str
    backing_account_id: int
    backing_account_name: str
    balance_cents: int
    points: list[ProjectionPointRead]


class ProjectionExcludedItemRead(BaseModel):
    """A forecast item that could not be projected, with a machine-readable reason."""

    item_id: int
    reason: ProjectionExclusionReason


class ProjectionGoalCaseRead(BaseModel):
    """One pessimistic, expected, or optimistic goal result."""

    margin_cents: int | None
    passed: bool


class ProjectionGoalRead(BaseModel):
    """Evaluation of one agenda goal against the three projection cases."""

    agenda_entry_id: int
    goal_type: Literal["pot_target", "cash_check", "floor"]
    pessimistic: ProjectionGoalCaseRead
    expected: ProjectionGoalCaseRead
    optimistic: ProjectionGoalCaseRead
    rating: Literal["On track", "Likely", "At risk", "Off track"]
    extra_monthly_saving_cents: int


class ProjectionRead(BaseModel):
    """A projection result plus the window it was computed for.

    ``combined_*`` figures are null when no account has a known balance.
    """

    start_date: date
    end_date: date
    granularity: ProjectionGranularity
    floor_cents: int
    accounts: list[ProjectionAccountRead]
    combined_points: list[ProjectionPointRead]
    combined_min_balance_cents: int | None
    combined_min_balance_date: date | None
    combined_first_below_floor_date: date | None
    excluded: list[ProjectionExcludedItemRead]
    pots: list[ProjectionPotRead]
    unallocated_points: list[ProjectionPointRead]
    goals: list[ProjectionGoalRead]


AgendaTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]


class AgendaEntryFields(BaseModel):
    """Fields shared by create and merged update validation."""

    model_config = ConfigDict(extra="forbid")

    title: AgendaTitle
    date: dt.date
    notes: str | None = None
    goal_type: Literal["none", "pot_target", "cash_check", "floor"] = "none"
    target_kind: Literal["pot", "unallocated"] = "unallocated"
    target_virtual_account_id: int | None = Field(default=None, gt=0)
    target_account_id: int | None = Field(default=None, gt=0)
    goal_amount_cents: int | None = Field(default=None, ge=0)
    window_start: dt.date | None = None
    window_end: dt.date | None = None
    priority: int = Field(default=0, ge=0, le=100, exclude=True)

    @model_validator(mode="after")
    def validate_goal(self) -> "AgendaEntryFields":
        if self.window_start and self.window_end and self.window_start > self.window_end:
            raise ValueError("window_start must be on or before window_end")
        valid = (
            (
                self.goal_type == "none"
                and self.target_kind == "unallocated"
                and self.target_virtual_account_id is None
                and self.target_account_id is None
                and self.goal_amount_cents is None
            )
            or (
                self.goal_type == "pot_target"
                and self.target_kind == "pot"
                and self.target_virtual_account_id is not None
                and self.target_account_id is None
                and self.goal_amount_cents is not None
            )
            or (
                self.goal_type in ("cash_check", "floor")
                and self.goal_amount_cents is not None
                and (
                    (
                        self.target_kind == "pot"
                        and self.target_virtual_account_id is not None
                        and self.target_account_id is None
                    )
                    or (
                        self.target_kind == "unallocated"
                        and self.target_virtual_account_id is None
                        and self.target_account_id is not None
                    )
                )
            )
        )
        if not valid:
            raise ValueError("goal fields do not match goal_type")
        return self


class AgendaEntryCreate(AgendaEntryFields):
    """Fields accepted when a user creates an agenda entry."""


class AgendaEntryUpdate(BaseModel):
    """Partial update; the merged result is validated as a create would be.

    Non-nullable columns (``title`` and ``date``) reject an explicit ``null``.
    ``notes`` is nullable and accepts ``null`` to clear it. Unknown fields are
    rejected.
    """

    model_config = ConfigDict(extra="forbid")

    title: AgendaTitle | None = None
    date: dt.date | None = None
    notes: str | None = None
    goal_type: Literal["none", "pot_target", "cash_check", "floor"] | None = None
    target_kind: Literal["pot", "unallocated"] | None = None
    target_virtual_account_id: int | None = None
    target_account_id: int | None = None
    goal_amount_cents: int | None = None
    window_start: dt.date | None = None
    window_end: dt.date | None = None

    @field_validator("title", "date", mode="before")
    @classmethod
    def reject_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Field must not be null")
        return value


class AgendaEntryRead(BaseModel):
    """Public representation of an agenda entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    date: dt.date
    notes: str | None
    goal_type: str
    target_kind: Literal["pot", "unallocated"]
    target_virtual_account_id: int | None
    target_account_id: int | None
    goal_amount_cents: int | None
    window_start: dt.date | None
    window_end: dt.date | None
    priority: int
    created_at: datetime
