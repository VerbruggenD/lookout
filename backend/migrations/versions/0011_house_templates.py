"""Add template ownership metadata and template applications."""

import sqlalchemy as sa
from alembic import op

revision = "0011_house_templates"
down_revision = "0010_agenda_target_kind"
branch_labels = None
depends_on = None


TABLES = (
    "virtual_accounts",
    "forecast_items",
    "agenda_entries",
    "pot_allocations",
    "allocation_rules",
)


def upgrade() -> None:
    op.create_table(
        "template_applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.String(255), nullable=False, unique=True),
        sa.Column("template_key", sa.String(100), nullable=False),
        sa.Column("backing_account_id", sa.Integer(), nullable=False),
        sa.Column("virtual_account_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["backing_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["virtual_account_id"], ["virtual_accounts.id"], ondelete="RESTRICT"
        ),
    )
    for table in TABLES:
        op.add_column(table, sa.Column("template_key", sa.String(100), nullable=True))
        op.add_column(table, sa.Column("template_application_id", sa.String(255), nullable=True))
        op.create_index(f"ix_{table}_template_key", table, ["template_key"])
        op.create_index(
            f"ix_{table}_template_application_id",
            table,
            ["template_application_id"],
        )

    op.drop_constraint("ck_agenda_entries_goal_amount_positive", "agenda_entries", type_="check")
    op.create_check_constraint(
        "ck_agenda_entries_goal_amount_positive",
        "agenda_entries",
        "goal_amount_cents IS NULL OR goal_amount_cents >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_agenda_entries_goal_amount_positive", "agenda_entries", type_="check")
    op.create_check_constraint(
        "ck_agenda_entries_goal_amount_positive",
        "agenda_entries",
        "goal_amount_cents IS NULL OR goal_amount_cents > 0",
    )
    for table in reversed(TABLES):
        op.drop_index(f"ix_{table}_template_application_id", table_name=table)
        op.drop_index(f"ix_{table}_template_key", table_name=table)
        op.drop_column(table, "template_application_id")
        op.drop_column(table, "template_key")
    op.drop_table("template_applications")
