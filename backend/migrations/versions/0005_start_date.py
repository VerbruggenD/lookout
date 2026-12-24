"""Envelopes start saving on a day (mapped to its budget month), not a calendar month.

Revision ID: 0005_start_date
Revises: 0004_finished_goals
"""

from alembic import op

revision = "0005_start_date"
down_revision = "0004_finished_goals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("envelopes", "start_month", new_column_name="start_date")


def downgrade() -> None:
    op.alter_column("envelopes", "start_date", new_column_name="start_month")
