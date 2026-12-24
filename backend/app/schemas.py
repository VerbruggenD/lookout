"""Pydantic schemas for users and the v2 envelope planner API."""

import datetime as dt
from typing import Annotated, Literal, Self

from fastapi_users import schemas
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.engine import Direction, Kind, MilestoneStatus, Mode, Repeat


class UserRead(schemas.BaseUser[int]):
    """Public representation of a user account."""


class UserCreate(schemas.BaseUserCreate):
    """Fields accepted when an administrator creates an account."""


class UserUpdate(schemas.BaseUserUpdate):
    """Fields a user or administrator may update on an account."""


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Color = Annotated[str, StringConstraints(to_lower=True, pattern=r"^#[0-9a-fA-F]{6}$")]
Cents = Annotated[int, Field(ge=-2_000_000_000, le=2_000_000_000)]
PositiveCents = Annotated[int, Field(gt=0, le=2_000_000_000)]
Bp = Annotated[int, Field(ge=0, le=10_000)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# People ---------------------------------------------------------------------


class PersonCreate(BaseModel):
    name: Name
    net_income_cents: Annotated[int, Field(ge=0, le=2_000_000_000)]
    save_bp: Bp


class PersonUpdate(BaseModel):
    name: Name | None = None
    net_income_cents: Annotated[int, Field(ge=0, le=2_000_000_000)] | None = None
    save_bp: Bp | None = None


class PersonRead(ORM):
    id: int
    name: str
    net_income_cents: int
    save_bp: int
    sort_order: int


# Envelopes ------------------------------------------------------------------

CreatableKind = Literal["fixed_costs", "savings_goal", "one_time_purchase"]


def check_rule(kind: str, mode: str, value: int, target: int | None, target_date: object) -> None:
    """Validate the rule combination for an envelope kind; raises ValueError."""
    if kind == Kind.BUFFER:
        if mode != Mode.NONE:
            raise ValueError("the buffer has no rule")
        return
    if mode == Mode.NONE:
        raise ValueError("choose fixed, percent or remainder")
    if kind in (Kind.FIXED_COSTS, Kind.ONE_TIME_PURCHASE) and mode != Mode.FIXED:
        raise ValueError("fixed costs and one-time purchases use a fixed amount")
    if mode == Mode.FIXED and value < 0:
        raise ValueError("a fixed amount cannot be negative")
    if mode == Mode.FIXED and value == 0 and kind == Kind.FIXED_COSTS:
        raise ValueError("fixed costs need a monthly amount")
    if mode == Mode.PERCENT and not 0 < value <= 10_000:
        raise ValueError("a percentage must be between 0.01% and 100%")
    if kind == Kind.ONE_TIME_PURCHASE and (target is None or target_date is None):
        raise ValueError("a one-time purchase needs a target amount and a date")


class EnvelopeCreate(BaseModel):
    name: Name
    kind: CreatableKind
    rule_mode: Literal["fixed", "percent", "remainder"]
    rule_value: Annotated[int, Field(ge=0, le=2_000_000_000)] = 0
    color: Color | None = None
    target_cents: PositiveCents | None = None
    target_date: dt.date | None = None
    start_date: dt.date | None = None
    # Money already saved for it: moved out of the buffer, so the total stays the same.
    from_buffer_cents: Annotated[int, Field(ge=0, le=2_000_000_000)] = 0
    spend_monthly: bool = False

    @model_validator(mode="after")
    def _rule(self) -> Self:
        if self.rule_mode == Mode.REMAINDER:
            self.rule_value = 0
        check_rule(self.kind, self.rule_mode, self.rule_value, self.target_cents, self.target_date)
        if self.spend_monthly and self.kind != Kind.FIXED_COSTS:
            raise ValueError("only fixed costs can be paid out every month")
        if self.start_date and self.target_date and self.start_date > self.target_date:
            raise ValueError("start saving before the goal date")
        return self


class EnvelopeUpdate(BaseModel):
    name: Name | None = None
    rule_mode: Literal["fixed", "percent", "remainder"] | None = None
    rule_value: Annotated[int, Field(ge=0, le=2_000_000_000)] | None = None
    color: Color | None = None
    target_cents: PositiveCents | None = None
    target_date: dt.date | None = None
    start_date: dt.date | None = None
    opening_balance_cents: Cents | None = None  # the buffer only, before the first close
    spend_monthly: bool | None = None


class EnvelopeRead(ORM):
    id: int
    name: str
    kind: Kind
    rule_mode: Mode
    rule_value: int
    priority: int
    color: str
    target_cents: int | None
    target_date: dt.date | None
    start_date: dt.date | None
    opening_balance_cents: int
    is_archived: bool
    spend_monthly: bool
    balance_cents: int = 0
    locked: bool = False


class EnvelopeOrder(BaseModel):
    ids: Annotated[list[int], Field(min_length=1)]


class TransferCreate(BaseModel):
    from_envelope_id: int
    to_envelope_id: int
    amount_cents: PositiveCents
    note: Annotated[str, StringConstraints(max_length=500)] | None = None

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        if self.from_envelope_id == self.to_envelope_id:
            raise ValueError("choose two different envelopes")
        return self


# Milestones -----------------------------------------------------------------


class MilestoneCreate(BaseModel):
    envelope_id: int
    title: Title
    date: dt.date
    amount_cents: PositiveCents


class MilestoneUpdate(BaseModel):
    envelope_id: int | None = None
    title: Title | None = None
    date: dt.date | None = None
    amount_cents: PositiveCents | None = None


class MilestoneRead(ORM):
    id: int
    envelope_id: int
    title: str
    date: dt.date
    amount_cents: int


# Planned items --------------------------------------------------------------


class PlannedCreate(BaseModel):
    envelope_id: int | None = None
    direction: Direction
    title: Title
    amount_cents: PositiveCents
    date: dt.date
    repeat: Repeat = Repeat.NONE
    end_date: dt.date | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.direction is Direction.OUT and self.envelope_id is None:
            raise ValueError("an expense must be paid from an envelope")
        if self.end_date is not None and self.end_date < self.date:
            raise ValueError("the end date must not be before the date")
        return self


class PlannedUpdate(BaseModel):
    envelope_id: int | None = None
    title: Title | None = None
    amount_cents: PositiveCents | None = None
    date: dt.date | None = None
    repeat: Repeat | None = None
    end_date: dt.date | None = None


class PlannedRead(ORM):
    id: int
    envelope_id: int | None
    direction: Direction
    title: str
    amount_cents: int
    date: dt.date
    repeat: Repeat
    end_date: dt.date | None


# Real accounts --------------------------------------------------------------


class RealAccountCreate(BaseModel):
    name: Name


class RealAccountUpdate(BaseModel):
    name: Name | None = None
    is_active: bool | None = None


class RealAccountRead(ORM):
    id: int
    name: str
    sort_order: int
    is_active: bool


# Household ------------------------------------------------------------------


class HouseholdRead(ORM):
    month_start_day: int


class HouseholdUpdate(BaseModel):
    month_start_day: Annotated[int, Field(ge=1, le=28)]


# Projection -----------------------------------------------------------------


class ProjectionEnvelopeMonth(BaseModel):
    envelope_id: int
    balance_cents: int
    allocated_cents: int = 0
    income_cents: int = 0
    spent_cents: int = 0
    rebalance_cents: int = 0
    shortfall_cents: int = 0


class ProjectionMonth(BaseModel):
    month: dt.date
    actual: bool
    savings_cents: int
    free_cents: int
    total_cents: int
    items: list[ProjectionEnvelopeMonth]


class ProjectionMilestone(BaseModel):
    id: int
    envelope_id: int
    title: str
    date: dt.date
    amount_cents: int
    projected_cents: int | None
    status: MilestoneStatus | Literal["past"]
    extra_per_month_cents: int


class ProjectionExpense(BaseModel):
    planned_item_id: int
    envelope_id: int
    title: str
    month: dt.date
    amount_cents: int


class ProjectionRead(BaseModel):
    month_start_day: int
    current_month: dt.date
    first_month: dt.date
    last_closed_month: dt.date | None
    monthly_savings_cents: int
    envelopes: list[EnvelopeRead]
    past_envelopes: list[EnvelopeRead] = []  # finished or deleted envelopes in the history
    months: list[ProjectionMonth]
    milestones: list[ProjectionMilestone]
    expenses: list[ProjectionExpense]


# Month close ----------------------------------------------------------------


class ClosePreviewEnvelope(BaseModel):
    envelope_id: int
    start_cents: int
    income_cents: int
    allocated_cents: int


class ClosePreviewItem(BaseModel):
    planned_item_id: int | None
    envelope_id: int
    title: str
    amount_cents: int


class ClosePreview(BaseModel):
    month: dt.date
    savings_cents: int
    envelopes: list[ClosePreviewEnvelope]
    planned_expenses: list[ClosePreviewItem]
    auto_buffer_limit_cents: int


class CloseBalanceIn(BaseModel):
    real_account_id: int
    balance_cents: Cents


class CloseSpentIn(BaseModel):
    envelope_id: int
    amount_cents: PositiveCents
    planned_item_id: int | None = None
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


class CloseAdjustmentIn(BaseModel):
    envelope_id: int
    amount_cents: Cents


class CloseCreate(BaseModel):
    month: dt.date
    balances: Annotated[list[CloseBalanceIn], Field(min_length=1)]
    spent: list[CloseSpentIn] = []
    adjustments: list[CloseAdjustmentIn] = []


class CloseRead(BaseModel):
    id: int
    month: dt.date
    actual_total_cents: int
    planned_total_cents: int
    difference_cents: int
    balances: list[CloseBalanceIn]
