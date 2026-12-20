"""Create virtual accounts.

Revision ID: 0006_virtual_accounts
Revises: 0005_agenda_entries
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_virtual_accounts"
down_revision = "0005_agenda_entries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "virtual_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("backing_account_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("length(trim(name)) > 0", name="ck_virtual_accounts_name_not_empty"),
        sa.CheckConstraint("kind IN ('savings', 'spending')", name="ck_virtual_accounts_kind"),
        sa.ForeignKeyConstraint(["backing_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_virtual_accounts_backing_account_id", "virtual_accounts", ["backing_account_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_virtual_accounts_backing_account_id", table_name="virtual_accounts")
    op.drop_table("virtual_accounts")
