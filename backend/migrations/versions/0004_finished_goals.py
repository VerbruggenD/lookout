"""Remember which month close finished (archived) a goal envelope.

Revision ID: 0004_finished_goals
Revises: 0003_month_start
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_finished_goals"
down_revision = "0003_month_start"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("envelopes", sa.Column("finished_close_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_envelopes_finished_close_id_month_closes",
        "envelopes",
        "month_closes",
        ["finished_close_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_envelopes_finished_close_id_month_closes", "envelopes", type_="foreignkey"
    )
    op.drop_column("envelopes", "finished_close_id")
