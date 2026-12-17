"""Create the forecast_items table.

Revision ID: 0004_forecast_items
Revises: 0003_balance_snapshots
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_forecast_items"
down_revision = "0003_balance_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forecast_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("transfer_to_account_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("amount_low_cents", sa.Integer(), nullable=True),
        sa.Column("amount_high_cents", sa.Integer(), nullable=True),
        sa.Column("slack_days", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("recurrence_rule", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("is_confirmed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('income', 'expense', 'transfer')",
            name="ck_forecast_items_kind",
        ),
        sa.CheckConstraint(
            "length(trim(description)) > 0",
            name="ck_forecast_items_description_not_empty",
        ),
        sa.CheckConstraint(
            "amount_cents > 0",
            name="ck_forecast_items_amount_positive",
        ),
        sa.CheckConstraint(
            "amount_low_cents IS NULL OR amount_low_cents > 0",
            name="ck_forecast_items_amount_low_positive",
        ),
        sa.CheckConstraint(
            "amount_high_cents IS NULL OR amount_high_cents > 0",
            name="ck_forecast_items_amount_high_positive",
        ),
        sa.CheckConstraint(
            "amount_low_cents IS NULL OR amount_high_cents IS NULL "
            "OR amount_low_cents <= amount_high_cents",
            name="ck_forecast_items_amount_range_order",
        ),
        sa.CheckConstraint(
            "(amount_low_cents IS NULL OR amount_low_cents <= amount_cents) "
            "AND (amount_high_cents IS NULL OR amount_cents <= amount_high_cents)",
            name="ck_forecast_items_amount_within_range",
        ),
        sa.CheckConstraint(
            "slack_days >= 0",
            name="ck_forecast_items_slack_days_non_negative",
        ),
        sa.CheckConstraint(
            "end_date IS NULL OR end_date >= start_date",
            name="ck_forecast_items_end_after_start",
        ),
        sa.CheckConstraint(
            "(kind = 'transfer') = (transfer_to_account_id IS NOT NULL)",
            name="ck_forecast_items_transfer_target",
        ),
        sa.CheckConstraint(
            "transfer_to_account_id IS NULL OR transfer_to_account_id <> account_id",
            name="ck_forecast_items_transfer_target_distinct",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name="fk_forecast_items_account_id_accounts",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["transfer_to_account_id"],
            ["accounts.id"],
            name="fk_forecast_items_transfer_to_account_id_accounts",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_forecast_items"),
    )
    op.create_index(
        "ix_forecast_items_account_id",
        "forecast_items",
        ["account_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_forecast_items_account_id", table_name="forecast_items")
    op.drop_table("forecast_items")
