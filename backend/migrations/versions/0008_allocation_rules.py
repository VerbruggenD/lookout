"""Add planned allocation rules for forecast items."""

import sqlalchemy as sa
from alembic import op

revision = "0008_allocation_rules"
down_revision = "0007_pot_allocations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "allocation_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        # Scenarios are not present in the current schema; keep the design's identifier.
        sa.Column("scenario_id", sa.Integer(), nullable=False),
        sa.Column(
            "virtual_account_id",
            sa.Integer(),
            sa.ForeignKey("virtual_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "source_item_id",
            sa.Integer(),
            sa.ForeignKey("forecast_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.CheckConstraint("mode IN ('fixed', 'percent')", name="mode"),
        sa.CheckConstraint("value > 0", name="value_positive"),
        sa.CheckConstraint("mode != 'percent' OR value <= 10000", name="percent_value_max"),
        sa.CheckConstraint("end_date IS NULL OR end_date >= start_date", name="end_after_start"),
    )
    op.create_index("ix_allocation_rules_scenario_id", "allocation_rules", ["scenario_id"])
    op.create_index(
        "ix_allocation_rules_virtual_account_id", "allocation_rules", ["virtual_account_id"]
    )
    op.create_index("ix_allocation_rules_source_item_id", "allocation_rules", ["source_item_id"])


def downgrade() -> None:
    op.drop_index("ix_allocation_rules_source_item_id", table_name="allocation_rules")
    op.drop_index("ix_allocation_rules_virtual_account_id", table_name="allocation_rules")
    op.drop_index("ix_allocation_rules_scenario_id", table_name="allocation_rules")
    op.drop_table("allocation_rules")
