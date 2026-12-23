"""Add the household month start day and envelopes paid out every month.

Revision ID: 0003_month_start
Revises: 0002_envelopes
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_month_start"
down_revision = "0002_envelopes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "envelopes",
        sa.Column("spend_monthly", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_check_constraint(
        "ck_envelopes_spend_monthly_fixed_costs",
        "envelopes",
        "NOT spend_monthly OR kind = 'fixed_costs'",
    )
    op.create_table(
        "household",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("month_start_day", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_household_single_row"),
        sa.CheckConstraint(
            "month_start_day BETWEEN 1 AND 28", name="ck_household_month_start_day_range"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_household"),
    )
    op.execute("INSERT INTO household (id, month_start_day) VALUES (1, 1)")


def downgrade() -> None:
    op.drop_table("household")
    op.drop_constraint("ck_envelopes_spend_monthly_fixed_costs", "envelopes", type_="check")
    op.drop_column("envelopes", "spend_monthly")
