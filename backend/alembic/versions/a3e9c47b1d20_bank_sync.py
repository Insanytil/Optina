"""Bank connections (Enable Banking), linked accounts, rules and imported entries.

Revision ID: a3e9c47b1d20
Revises: d8a41c6e2f90
"""
from alembic import op
import sqlalchemy as sa

revision = "a3e9c47b1d20"
down_revision = "d8a41c6e2f90"
branch_labels = None
depends_on = None

TIMESTAMPS = (
    lambda: sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    lambda: sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
)


def upgrade():
    op.create_table(
        "bank_connections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("aspsp_name", sa.String(255), nullable=False),
        sa.Column("aspsp_country", sa.String(2), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("state", sa.String(64), nullable=True, unique=True),
        sa.Column("session_id", sa.String(255), nullable=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        *(column() for column in TIMESTAMPS),
        sa.UniqueConstraint("id", "user_id", name="uq_bank_connections_owner"),
        sa.CheckConstraint("status IN ('pending', 'active', 'expired')", name="valid_status"),
    )
    op.create_table(
        "bank_accounts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("account_uid", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("iban", sa.String(64), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("wallet_id", sa.Uuid(), nullable=True),
        sa.Column("import_from", sa.Date(), nullable=True),
        sa.Column("bank_balance", sa.Numeric(19, 2), nullable=True),
        sa.Column("balance_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        *(column() for column in TIMESTAMPS),
        sa.UniqueConstraint("connection_id", "account_uid", name="uq_bank_accounts_uid"),
        sa.UniqueConstraint("id", "user_id", name="uq_bank_accounts_owner"),
        sa.UniqueConstraint("wallet_id", name="uq_bank_accounts_wallet"),
        sa.ForeignKeyConstraint(["connection_id", "user_id"], ["bank_connections.id", "bank_connections.user_id"],
                                name="fk_bank_accounts_connection_owner", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["wallet_id"], ["wallets.id"], name="fk_bank_accounts_wallet", ondelete="SET NULL"),
    )
    op.create_table(
        "bank_ignored_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("bank_account_id", sa.Uuid(), sa.ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("bank_ref", sa.String(255), nullable=False),
        *(column() for column in TIMESTAMPS),
        sa.UniqueConstraint("bank_account_id", "bank_ref", name="uq_bank_ignored_entries_ref"),
    )
    op.create_table(
        "category_rules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("pattern", sa.String(100), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        *(column() for column in TIMESTAMPS),
        sa.UniqueConstraint("user_id", "pattern", name="uq_category_rules_pattern"),
        sa.ForeignKeyConstraint(["category_id", "user_id"], ["categories.id", "categories.user_id"],
                                name="fk_category_rules_category_owner", ondelete="CASCADE"),
    )

    op.add_column("wallet_transactions", sa.Column("bank_account_id", sa.Uuid(), nullable=True))
    op.add_column("wallet_transactions", sa.Column("bank_ref", sa.String(255), nullable=True))
    op.add_column("wallet_transactions", sa.Column("possible_duplicate", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("wallet_transactions", sa.Column("bank_communication", sa.Text(), nullable=True))
    op.add_column("wallet_transactions", sa.Column("counterparty_iban", sa.String(34), nullable=True))
    op.create_foreign_key("fk_wallet_transactions_bank_account", "wallet_transactions", "bank_accounts",
                          ["bank_account_id"], ["id"], ondelete="SET NULL")
    op.create_index("uq_wallet_transactions_bank_ref", "wallet_transactions", ["bank_account_id", "bank_ref"],
                    unique=True, postgresql_where=sa.text("bank_ref IS NOT NULL"))
    # Imported entries may wait without a category.
    op.execute("ALTER TABLE wallet_transactions DROP CONSTRAINT IF EXISTS category_kind")
    op.execute("ALTER TABLE wallet_transactions DROP CONSTRAINT IF EXISTS ck_wallet_transactions_category_kind")
    op.create_check_constraint("category_kind", "wallet_transactions", "kind = 'standard' OR category_id IS NULL")


def downgrade():
    op.execute("DELETE FROM wallet_transactions WHERE kind = 'standard' AND category_id IS NULL")
    op.execute("ALTER TABLE wallet_transactions DROP CONSTRAINT IF EXISTS category_kind")
    op.create_check_constraint("category_kind", "wallet_transactions",
                               "(kind = 'standard' AND category_id IS NOT NULL) OR (kind = 'opening_balance' AND category_id IS NULL)")
    op.drop_index("uq_wallet_transactions_bank_ref", table_name="wallet_transactions")
    op.drop_constraint("fk_wallet_transactions_bank_account", "wallet_transactions", type_="foreignkey")
    for column in ("counterparty_iban", "bank_communication", "possible_duplicate", "bank_ref", "bank_account_id"):
        op.drop_column("wallet_transactions", column)
    for table in ("category_rules", "bank_ignored_entries", "bank_accounts", "bank_connections"):
        op.drop_table(table)
