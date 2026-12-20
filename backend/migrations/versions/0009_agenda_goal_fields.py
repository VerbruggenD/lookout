"""Add goal fields to agenda entries."""

import sqlalchemy as sa
from alembic import op

revision = "0009_agenda_goal_fields"
down_revision = "0008_allocation_rules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agenda_entries",
        sa.Column("goal_type", sa.String(20), server_default="none", nullable=False),
    )
    op.add_column(
        "agenda_entries", sa.Column("target_virtual_account_id", sa.Integer(), nullable=True)
    )
    op.add_column("agenda_entries", sa.Column("target_account_id", sa.Integer(), nullable=True))
    op.add_column("agenda_entries", sa.Column("goal_amount_cents", sa.Integer(), nullable=True))
    op.add_column("agenda_entries", sa.Column("window_start", sa.Date(), nullable=True))
    op.add_column("agenda_entries", sa.Column("window_end", sa.Date(), nullable=True))
    op.add_column(
        "agenda_entries", sa.Column("priority", sa.Integer(), server_default="0", nullable=False)
    )
    op.create_foreign_key(
        "fk_agenda_entries_target_virtual_account_id_virtual_accounts",
        "agenda_entries",
        "virtual_accounts",
        ["target_virtual_account_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_agenda_entries_target_account_id_accounts",
        "agenda_entries",
        "accounts",
        ["target_account_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_agenda_entries_goal_type",
        "agenda_entries",
        "goal_type IN ('none', 'pot_target', 'cash_check', 'floor')",
    )
    op.create_check_constraint(
        "ck_agenda_entries_goal_amount_positive",
        "agenda_entries",
        "goal_amount_cents IS NULL OR goal_amount_cents > 0",
    )
    op.create_check_constraint(
        "ck_agenda_entries_priority_range",
        "agenda_entries",
        "priority >= 0 AND priority <= 100",
    )
    op.create_check_constraint(
        "ck_agenda_entries_window_order",
        "agenda_entries",
        "window_start IS NULL OR window_end IS NULL OR window_start <= window_end",
    )
    op.create_check_constraint(
        "ck_agenda_entries_goal_fields",
        "agenda_entries",
        "(goal_type = 'none' AND target_virtual_account_id IS NULL "
        "AND target_account_id IS NULL AND goal_amount_cents IS NULL) OR "
        "(goal_type = 'pot_target' AND target_virtual_account_id IS NOT NULL "
        "AND target_account_id IS NULL AND goal_amount_cents IS NOT NULL) OR "
        "(goal_type IN ('cash_check', 'floor') AND target_virtual_account_id IS NULL "
        "AND target_account_id IS NOT NULL AND goal_amount_cents IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_agenda_entries_goal_fields", "agenda_entries", type_="check")
    op.drop_constraint("ck_agenda_entries_window_order", "agenda_entries", type_="check")
    op.drop_constraint("ck_agenda_entries_goal_amount_positive", "agenda_entries", type_="check")
    op.drop_constraint("ck_agenda_entries_priority_range", "agenda_entries", type_="check")
    op.drop_constraint("ck_agenda_entries_goal_type", "agenda_entries", type_="check")
    op.drop_constraint(
        "fk_agenda_entries_target_account_id_accounts", "agenda_entries", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_agenda_entries_target_virtual_account_id_virtual_accounts",
        "agenda_entries",
        type_="foreignkey",
    )
    for name in (
        "priority",
        "window_end",
        "window_start",
        "goal_amount_cents",
        "target_account_id",
        "target_virtual_account_id",
        "goal_type",
    ):
        op.drop_column("agenda_entries", name)
