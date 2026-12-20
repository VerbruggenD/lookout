"""Create append-only pot allocation ledger."""

import sqlalchemy as sa
from alembic import op

revision = "0007_pot_allocations"
down_revision = "0006_virtual_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pot_allocations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "virtual_account_id",
            sa.Integer(),
            sa.ForeignKey("virtual_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount_cents > 0", name="amount_positive"),
        sa.CheckConstraint("kind IN ('allocate', 'release')", name="kind"),
    )
    op.create_index(
        "ix_pot_allocations_virtual_account_id", "pot_allocations", ["virtual_account_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_pot_allocations_virtual_account_id", table_name="pot_allocations")
    op.drop_table("pot_allocations")
