"""Add agenda goal target discriminator."""

import sqlalchemy as sa
from alembic import op

revision = "0010_agenda_target_kind"
down_revision = "0009_agenda_goal_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agenda_entries",
        sa.Column("target_kind", sa.String(20), server_default="unallocated", nullable=False),
    )
    op.create_check_constraint(
        "ck_agenda_entries_target_kind",
        "agenda_entries",
        "target_kind IN ('pot', 'unallocated')",
    )
    op.drop_constraint("ck_agenda_entries_goal_fields", "agenda_entries", type_="check")
    op.create_check_constraint(
        "ck_agenda_entries_goal_fields",
        "agenda_entries",
        "(goal_type = 'none' AND target_kind = 'unallocated' AND target_virtual_account_id IS NULL "
        "AND target_account_id IS NULL AND goal_amount_cents IS NULL) OR "
        "(goal_type = 'pot_target' AND target_kind = 'pot' "
        "AND target_virtual_account_id IS NOT NULL "
        "AND target_account_id IS NULL AND goal_amount_cents IS NOT NULL) OR "
        "(goal_type IN ('cash_check', 'floor') AND goal_amount_cents IS NOT NULL AND "
        "((target_kind = 'pot' AND target_virtual_account_id IS NOT NULL "
        "AND target_account_id IS NULL) OR "
        "(target_kind = 'unallocated' AND target_virtual_account_id IS NULL "
        "AND target_account_id IS NOT NULL)))",
    )


def downgrade() -> None:
    op.drop_constraint("ck_agenda_entries_goal_fields", "agenda_entries", type_="check")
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
    op.drop_constraint("ck_agenda_entries_target_kind", "agenda_entries", type_="check")
    op.drop_column("agenda_entries", "target_kind")
