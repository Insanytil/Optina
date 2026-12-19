"""Transfers between wallets: two legs sharing a transfer id.

Revision ID: b7f3a91c2d45
Revises: a3e9c47b1d20
"""
from alembic import op
import sqlalchemy as sa

revision = "b7f3a91c2d45"
down_revision = "a3e9c47b1d20"
branch_labels = None
depends_on = None


def drop_check(name):
    # The constraint may carry the naming-convention prefix depending on how it was created.
    op.execute(f"ALTER TABLE wallet_transactions DROP CONSTRAINT IF EXISTS {name}")
    op.execute(f"ALTER TABLE wallet_transactions DROP CONSTRAINT IF EXISTS ck_wallet_transactions_{name}")


def upgrade():
    op.add_column("wallet_transactions", sa.Column("transfer_id", sa.Uuid(), nullable=True))
    op.add_column("wallet_transactions", sa.Column("counterpart_wallet_id", sa.Uuid(), nullable=True))
    drop_check("valid_kind")
    op.execute("ALTER TABLE wallet_transactions ADD CONSTRAINT valid_kind CHECK (kind IN ('standard', 'opening_balance', 'transfer'))")
    op.execute("ALTER TABLE wallet_transactions ADD CONSTRAINT transfer_legs CHECK "
               "((kind = 'transfer') = (transfer_id IS NOT NULL AND counterpart_wallet_id IS NOT NULL))")
    op.execute("ALTER TABLE wallet_transactions ADD CONSTRAINT transfer_other_wallet CHECK "
               "(counterpart_wallet_id IS NULL OR counterpart_wallet_id <> wallet_id)")
    op.create_foreign_key("fk_wallet_transactions_counterpart_owner", "wallet_transactions", "wallets",
                          ["counterpart_wallet_id", "user_id"], ["id", "user_id"], ondelete="RESTRICT")
    op.create_index("uq_wallet_transactions_transfer_leg", "wallet_transactions", ["transfer_id", "type"],
                    unique=True, postgresql_where=sa.text("transfer_id IS NOT NULL"))


def downgrade():
    # Legs become ordinary movements again; they keep their effect on balances.
    op.drop_index("uq_wallet_transactions_transfer_leg", table_name="wallet_transactions")
    op.drop_constraint("fk_wallet_transactions_counterpart_owner", "wallet_transactions", type_="foreignkey")
    drop_check("transfer_other_wallet")
    drop_check("transfer_legs")
    op.execute("UPDATE wallet_transactions SET kind = 'standard' WHERE kind = 'transfer'")
    drop_check("valid_kind")
    op.execute("ALTER TABLE wallet_transactions ADD CONSTRAINT valid_kind CHECK (kind IN ('standard', 'opening_balance'))")
    op.drop_column("wallet_transactions", "counterpart_wallet_id")
    op.drop_column("wallet_transactions", "transfer_id")
