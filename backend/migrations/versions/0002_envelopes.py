"""Create the v2 envelope planner tables and the built-in Buffer envelope.

Revision ID: 0002_envelopes
Revises: 0001_users
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_envelopes"
down_revision = "0001_users"
branch_labels = None
depends_on = None


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _ck(table: str, name: str, sql: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(sql, name=f"ck_{table}_{name}")


def upgrade() -> None:
    op.create_table(
        "people",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("net_income_cents", sa.Integer(), nullable=False),
        sa.Column("save_bp", sa.Integer(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _created_at(),
        _ck("people", "name_not_empty", "length(trim(name)) > 0"),
        _ck("people", "income_non_negative", "net_income_cents >= 0"),
        _ck("people", "save_bp_range", "save_bp >= 0 AND save_bp <= 10000"),
        sa.PrimaryKeyConstraint("id", name="pk_people"),
    )

    op.create_table(
        "envelopes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("rule_mode", sa.String(20), nullable=False),
        sa.Column("rule_value", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("priority", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("target_cents", sa.Integer(), nullable=True),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("start_month", sa.Date(), nullable=True),
        sa.Column(
            "opening_balance_cents", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.false(), nullable=False),
        _created_at(),
        _ck("envelopes", "name_not_empty", "length(trim(name)) > 0"),
        _ck(
            "envelopes",
            "kind",
            "kind IN ('fixed_costs', 'savings_goal', 'one_time_purchase', 'buffer')",
        ),
        _ck("envelopes", "rule_mode", "rule_mode IN ('fixed', 'percent', 'remainder', 'none')"),
        _ck("envelopes", "rule_value_non_negative", "rule_value >= 0"),
        _ck("envelopes", "percent_max", "rule_mode != 'percent' OR rule_value <= 10000"),
        _ck("envelopes", "buffer_has_no_rule", "(kind = 'buffer') = (rule_mode = 'none')"),
        _ck(
            "envelopes",
            "fixed_kinds_use_fixed",
            "kind NOT IN ('fixed_costs', 'one_time_purchase') OR rule_mode = 'fixed'",
        ),
        _ck("envelopes", "target_positive", "target_cents IS NULL OR target_cents > 0"),
        _ck("envelopes", "color_hex", "color ~ '^#[0-9a-f]{6}$'"),
        sa.PrimaryKeyConstraint("id", name="pk_envelopes"),
    )

    op.create_table(
        "milestones",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("envelope_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        _created_at(),
        _ck("milestones", "title_not_empty", "length(trim(title)) > 0"),
        _ck("milestones", "amount_positive", "amount_cents > 0"),
        sa.ForeignKeyConstraint(
            ["envelope_id"],
            ["envelopes.id"],
            name="fk_milestones_envelope_id_envelopes",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_milestones"),
    )
    op.create_index("ix_milestones_envelope_id", "milestones", ["envelope_id"])

    op.create_table(
        "planned_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("envelope_id", sa.Integer(), nullable=True),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("repeat", sa.String(10), server_default=sa.text("'none'"), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        _created_at(),
        _ck("planned_items", "title_not_empty", "length(trim(title)) > 0"),
        _ck("planned_items", "direction", "direction IN ('in', 'out')"),
        _ck("planned_items", "amount_positive", "amount_cents > 0"),
        _ck("planned_items", "repeat", "repeat IN ('none', 'monthly', 'yearly')"),
        _ck(
            "planned_items",
            "out_needs_envelope",
            "direction = 'in' OR envelope_id IS NOT NULL",
        ),
        _ck("planned_items", "end_after_start", "end_date IS NULL OR end_date >= date"),
        sa.ForeignKeyConstraint(
            ["envelope_id"],
            ["envelopes.id"],
            name="fk_planned_items_envelope_id_envelopes",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_planned_items"),
    )
    op.create_index("ix_planned_items_envelope_id", "planned_items", ["envelope_id"])

    op.create_table(
        "real_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        _created_at(),
        _ck("real_accounts", "name_not_empty", "length(trim(name)) > 0"),
        sa.PrimaryKeyConstraint("id", name="pk_real_accounts"),
    )

    op.create_table(
        "month_closes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("actual_total_cents", sa.Integer(), nullable=False),
        sa.Column("planned_total_cents", sa.Integer(), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        _created_at(),
        _ck("month_closes", "month_first_day", "extract(day from month) = 1"),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name="fk_month_closes_created_by_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_month_closes"),
        sa.UniqueConstraint("month", name="uq_month_closes_month"),
    )

    op.create_table(
        "close_balances",
        sa.Column("close_id", sa.Integer(), nullable=False),
        sa.Column("real_account_id", sa.Integer(), nullable=False),
        sa.Column("balance_cents", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["close_id"],
            ["month_closes.id"],
            name="fk_close_balances_close_id_month_closes",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["real_account_id"],
            ["real_accounts.id"],
            name="fk_close_balances_real_account_id_real_accounts",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("close_id", "real_account_id", name="pk_close_balances"),
    )

    op.create_table(
        "moves",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("close_id", sa.Integer(), nullable=True),
        sa.Column("envelope_id", sa.Integer(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("planned_item_id", sa.Integer(), nullable=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        _created_at(),
        _ck(
            "moves",
            "reason",
            "reason IN ('saved', 'income', 'spent', 'rebalance', 'transfer')",
        ),
        _ck("moves", "amount_not_zero", "amount_cents <> 0"),
        _ck("moves", "close_unless_transfer", "(reason = 'transfer') = (close_id IS NULL)"),
        sa.ForeignKeyConstraint(
            ["close_id"],
            ["month_closes.id"],
            name="fk_moves_close_id_month_closes",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["envelope_id"],
            ["envelopes.id"],
            name="fk_moves_envelope_id_envelopes",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["planned_item_id"],
            ["planned_items.id"],
            name="fk_moves_planned_item_id_planned_items",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_moves"),
    )
    op.create_index("ix_moves_close_id", "moves", ["close_id"])
    op.create_index("ix_moves_envelope_id", "moves", ["envelope_id"])

    # The built-in Buffer envelope: takes whatever the waterfall leaves over.
    op.execute(
        "INSERT INTO envelopes (name, kind, rule_mode, rule_value, priority, color) "
        "VALUES ('Buffer', 'buffer', 'none', 0, 1000000, '#8a9ba3')"
    )


def downgrade() -> None:
    op.drop_index("ix_moves_envelope_id", table_name="moves")
    op.drop_index("ix_moves_close_id", table_name="moves")
    op.drop_table("moves")
    op.drop_table("close_balances")
    op.drop_table("month_closes")
    op.drop_table("real_accounts")
    op.drop_index("ix_planned_items_envelope_id", table_name="planned_items")
    op.drop_table("planned_items")
    op.drop_index("ix_milestones_envelope_id", table_name="milestones")
    op.drop_table("milestones")
    op.drop_table("envelopes")
    op.drop_table("people")
