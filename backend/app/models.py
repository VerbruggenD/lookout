"""SQLAlchemy models: users and sessions, plus the v2 envelope planner tables."""

import datetime as dt
from datetime import datetime

from fastapi_users_db_sqlalchemy import SQLAlchemyBaseUserTable
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyBaseAccessTokenTable
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    false,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(SQLAlchemyBaseUserTable[int], Base):
    """A planner user; all users share the same financial data."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(  # pyright: ignore[reportIncompatibleVariableOverride]
        Integer, primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    access_tokens: Mapped[list["AccessToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AccessToken(SQLAlchemyBaseAccessTokenTable[int], Base):
    """Opaque server-side session token stored in the httpOnly cookie."""

    __tablename__ = "access_tokens"

    user_id: Mapped[int] = mapped_column(  # pyright: ignore[reportIncompatibleVariableOverride]
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped[User] = relationship(back_populates="access_tokens")


class Person(Base):
    """A household member whose net income feeds the monthly savings."""

    __tablename__ = "people"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
        CheckConstraint("net_income_cents >= 0", name="income_non_negative"),
        CheckConstraint("save_bp >= 0 AND save_bp <= 10000", name="save_bp_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    net_income_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    save_bp: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = _created_at()


class Envelope(Base):
    """A virtual pot of money; balance = opening balance + sum of its moves."""

    __tablename__ = "envelopes"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
        CheckConstraint(
            "kind IN ('fixed_costs', 'savings_goal', 'one_time_purchase', 'buffer')", name="kind"
        ),
        CheckConstraint("rule_mode IN ('fixed', 'percent', 'remainder', 'none')", name="rule_mode"),
        CheckConstraint("rule_value >= 0", name="rule_value_non_negative"),
        CheckConstraint("rule_mode != 'percent' OR rule_value <= 10000", name="percent_max"),
        CheckConstraint("(kind = 'buffer') = (rule_mode = 'none')", name="buffer_has_no_rule"),
        CheckConstraint(
            "kind NOT IN ('fixed_costs', 'one_time_purchase') OR rule_mode = 'fixed'",
            name="fixed_kinds_use_fixed",
        ),
        CheckConstraint("target_cents IS NULL OR target_cents > 0", name="target_positive"),
        CheckConstraint("color ~ '^#[0-9a-f]{6}$'", name="color_hex"),
        CheckConstraint(
            "NOT spend_monthly OR kind = 'fixed_costs'", name="spend_monthly_fixed_costs"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    rule_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    rule_value: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    color: Mapped[str] = mapped_column(String(7), nullable=False)
    target_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    start_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    opening_balance_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    spend_monthly: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    # Set when the close of the goal month finished (archived) the envelope; undo restores it.
    finished_close_id: Mapped[int | None] = mapped_column(
        ForeignKey("month_closes.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _created_at()


class Household(Base):
    """Household-wide settings; exactly one row (id 1)."""

    __tablename__ = "household"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("month_start_day BETWEEN 1 AND 28", name="month_start_day_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    month_start_day: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))


class Milestone(Base):
    """A dated balance an envelope should reach."""

    __tablename__ = "milestones"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="title_not_empty"),
        CheckConstraint("amount_cents > 0", name="amount_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    envelope_id: Mapped[int] = mapped_column(
        ForeignKey("envelopes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = _created_at()


class PlannedItem(Base):
    """A planned expense paid from an envelope, or a planned (one-time) income."""

    __tablename__ = "planned_items"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="title_not_empty"),
        CheckConstraint("direction IN ('in', 'out')", name="direction"),
        CheckConstraint("amount_cents > 0", name="amount_positive"),
        CheckConstraint("repeat IN ('none', 'monthly', 'yearly')", name="repeat"),
        CheckConstraint("direction = 'in' OR envelope_id IS NOT NULL", name="out_needs_envelope"),
        CheckConstraint("end_date IS NULL OR end_date >= date", name="end_after_start"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    envelope_id: Mapped[int | None] = mapped_column(
        ForeignKey("envelopes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    direction: Mapped[str] = mapped_column(String(3), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    repeat: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'none'"))
    end_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = _created_at()


class RealAccount(Base):
    """A bank account; only used to enter the actual balance at month close."""

    __tablename__ = "real_accounts"
    __table_args__ = (CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    created_at: Mapped[datetime] = _created_at()


class MonthClose(Base):
    """A closed month: actual bank total versus the planned envelope total."""

    __tablename__ = "month_closes"
    __table_args__ = (CheckConstraint("extract(day from month) = 1", name="month_first_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    month: Mapped[dt.date] = mapped_column(Date, nullable=False, unique=True)
    actual_total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    planned_total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _created_at()


class CloseBalance(Base):
    """The balance of one real account at a month close."""

    __tablename__ = "close_balances"

    close_id: Mapped[int] = mapped_column(
        ForeignKey("month_closes.id", ondelete="CASCADE"), primary_key=True
    )
    real_account_id: Mapped[int] = mapped_column(
        ForeignKey("real_accounts.id", ondelete="RESTRICT"), primary_key=True
    )
    balance_cents: Mapped[int] = mapped_column(Integer, nullable=False)


class Move(Base):
    """Money entering (+) or leaving (-) an envelope."""

    __tablename__ = "moves"
    __table_args__ = (
        CheckConstraint(
            "reason IN ('saved', 'income', 'spent', 'rebalance', 'transfer')", name="reason"
        ),
        CheckConstraint("amount_cents <> 0", name="amount_not_zero"),
        CheckConstraint("(reason = 'transfer') = (close_id IS NULL)", name="close_unless_transfer"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    close_id: Mapped[int | None] = mapped_column(
        ForeignKey("month_closes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    envelope_id: Mapped[int] = mapped_column(
        ForeignKey("envelopes.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    planned_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("planned_items.id", ondelete="SET NULL"), nullable=True
    )
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created_at()
