"""SQLAlchemy models for users, authentication tokens, accounts, balances, and plans."""

import datetime as dt
from datetime import date, datetime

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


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


class Account(Base):
    """A real bank account belonging to the household's shared planner."""

    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("type IN ('checking', 'savings')", name="account_type"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    iban: Mapped[str] = mapped_column(String(34), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        default="EUR",
        server_default=text("'EUR'"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    balance_snapshots: Mapped[list["BalanceSnapshot"]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class VirtualAccount(Base):
    """A named pot earmarking money held in a real account."""

    __tablename__ = "virtual_accounts"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
        CheckConstraint("kind IN ('savings', 'spending')", name="kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    backing_account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BalanceSnapshot(Base):
    """A manually entered balance for an account on a given date."""

    __tablename__ = "balance_snapshots"
    __table_args__ = (CheckConstraint("source IN ('manual', 'import')", name="snapshot_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    as_of_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    balance_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(
        String(20),
        default="manual",
        server_default=text("'manual'"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    account: Mapped[Account] = relationship(back_populates="balance_snapshots")


class ForecastItem(Base):
    """A planned income, expense, or transfer; plan data, never a bank fact.

    Phase 1 deliberately omits ``scenario_id``, ``virtual_account_id`` and
    ``category_id``: scenarios, virtual accounts and categories arrive in later
    phases, so their columns and foreign keys are added once those tables exist.
    """

    __tablename__ = "forecast_items"
    __table_args__ = (
        CheckConstraint("kind IN ('income', 'expense', 'transfer')", name="kind"),
        CheckConstraint("length(trim(description)) > 0", name="description_not_empty"),
        CheckConstraint("amount_cents > 0", name="amount_positive"),
        CheckConstraint(
            "amount_low_cents IS NULL OR amount_low_cents > 0",
            name="amount_low_positive",
        ),
        CheckConstraint(
            "amount_high_cents IS NULL OR amount_high_cents > 0",
            name="amount_high_positive",
        ),
        CheckConstraint(
            "amount_low_cents IS NULL OR amount_high_cents IS NULL "
            "OR amount_low_cents <= amount_high_cents",
            name="amount_range_order",
        ),
        CheckConstraint(
            "(amount_low_cents IS NULL OR amount_low_cents <= amount_cents) "
            "AND (amount_high_cents IS NULL OR amount_cents <= amount_high_cents)",
            name="amount_within_range",
        ),
        CheckConstraint("slack_days >= 0", name="slack_days_non_negative"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="end_after_start"),
        CheckConstraint(
            "(kind = 'transfer') = (transfer_to_account_id IS NOT NULL)",
            name="transfer_target",
        ),
        CheckConstraint(
            "transfer_to_account_id IS NULL OR transfer_to_account_id <> account_id",
            name="transfer_target_distinct",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # RESTRICT: deleting an account must not silently discard its plan items.
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    transfer_to_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_low_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    amount_high_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slack_days: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    start_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    recurrence_rule: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    is_confirmed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AgendaEntry(Base):
    """A dated marker or goal on the shared planner timeline."""

    __tablename__ = "agenda_entries"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="title_not_empty"),
        CheckConstraint("target_kind IN ('pot', 'unallocated')", name="target_kind"),
        CheckConstraint(
            "goal_type IN ('none', 'pot_target', 'cash_check', 'floor')", name="goal_type"
        ),
        CheckConstraint(
            "goal_amount_cents IS NULL OR goal_amount_cents > 0", name="goal_amount_positive"
        ),
        CheckConstraint("priority >= 0 AND priority <= 100", name="priority_range"),
        CheckConstraint(
            "window_start IS NULL OR window_end IS NULL OR window_start <= window_end",
            name="window_order",
        ),
        CheckConstraint(
            "(goal_type = 'none' AND target_virtual_account_id IS NULL "
            "AND target_account_id IS NULL AND goal_amount_cents IS NULL) OR "
            "(goal_type = 'pot_target' AND target_virtual_account_id IS NOT NULL "
            "AND target_kind = 'pot' AND target_account_id IS NULL "
            "AND goal_amount_cents IS NOT NULL) OR "
            "(goal_type IN ('cash_check', 'floor') AND goal_amount_cents IS NOT NULL AND "
            "((target_kind = 'pot' AND target_virtual_account_id IS NOT NULL "
            "AND target_account_id IS NULL) OR "
            "(target_kind = 'unallocated' AND target_virtual_account_id IS NULL "
            "AND target_account_id IS NOT NULL)))",
            name="goal_fields",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    date: Mapped[dt.date] = mapped_column(Date, nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    goal_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="none", server_default=text("'none'")
    )
    target_kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unallocated", server_default=text("'unallocated'")
    )
    target_virtual_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"), nullable=True
    )
    target_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=True
    )
    goal_amount_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    window_start: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    window_end: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    priority: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class PotAllocation(Base):
    """Immutable record of money allocated to or released from a pot."""

    __tablename__ = "pot_allocations"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="amount_positive"),
        CheckConstraint("kind IN ('allocate', 'release')", name="kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    virtual_account_id: Mapped[int] = mapped_column(
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AllocationRule(Base):
    """A planned fixed or percentage allocation from a forecast item to a pot."""

    __tablename__ = "allocation_rules"
    __table_args__ = (
        CheckConstraint("mode IN ('fixed', 'percent')", name="mode"),
        CheckConstraint("value > 0", name="value_positive"),
        CheckConstraint("mode != 'percent' OR value <= 10000", name="percent_value_max"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="end_after_start"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Scenarios are not modeled yet; this scalar intentionally leaves scenario FK deferred.
    scenario_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    virtual_account_id: Mapped[int] = mapped_column(
        ForeignKey("virtual_accounts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_item_id: Mapped[int] = mapped_column(
        ForeignKey("forecast_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    end_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
