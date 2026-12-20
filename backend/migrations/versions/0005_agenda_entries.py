"""Create the agenda_entries table.

Revision ID: 0005_agenda_entries
Revises: 0004_forecast_items
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_agenda_entries"
down_revision = "0004_forecast_items"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agenda_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(title)) > 0",
            name="ck_agenda_entries_title_not_empty",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agenda_entries"),
    )
    op.create_index("ix_agenda_entries_date", "agenda_entries", ["date"])


def downgrade() -> None:
    op.drop_index("ix_agenda_entries_date", table_name="agenda_entries")
    op.drop_table("agenda_entries")
