import uuid
from datetime import date as DateValue
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKeyConstraint, Index, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_entity import BaseEntity

if TYPE_CHECKING:
    from app.models.category import Category
    from app.models.wallet import Wallet


class TransactionType(StrEnum):
    EXPENSE = "expense"
    INCOME = "income"


class TransactionKind(StrEnum):
    STANDARD = "standard"
    OPENING_BALANCE = "opening_balance"
    # One leg of a move between two of the user's wallets: changes balances, not statistics.
    TRANSFER = "transfer"


class WalletTransaction(BaseEntity):
    __tablename__ = "wallet_transactions"
    __table_args__ = (
        ForeignKeyConstraint(["wallet_id", "user_id"], ["wallets.id", "wallets.user_id"], name="fk_wallet_transactions_wallet_owner", ondelete="RESTRICT"),
        ForeignKeyConstraint(["category_id", "user_id"], ["categories.id", "categories.user_id"], name="fk_wallet_transactions_category_owner", ondelete="RESTRICT"),
        ForeignKeyConstraint(["recurrence_id", "user_id"], ["recurrences.id", "recurrences.user_id"], name="fk_wallet_transactions_recurrence_owner", ondelete="RESTRICT"),
        CheckConstraint("amount > 0 AND amount <> 'NaN'::numeric", name="positive_amount"),
        CheckConstraint("type IN ('expense', 'income')", name="valid_type"),
        CheckConstraint("kind IN ('standard', 'opening_balance', 'transfer')", name="valid_kind"),
        ForeignKeyConstraint(["counterpart_wallet_id", "user_id"], ["wallets.id", "wallets.user_id"], name="fk_wallet_transactions_counterpart_owner", ondelete="RESTRICT"),
        CheckConstraint("(kind = 'transfer') = (transfer_id IS NOT NULL AND counterpart_wallet_id IS NOT NULL)", name="transfer_legs"),
        CheckConstraint("counterpart_wallet_id IS NULL OR counterpart_wallet_id <> wallet_id", name="transfer_other_wallet"),
        Index("uq_wallet_transactions_transfer_leg", "transfer_id", "type", unique=True, postgresql_where=text("transfer_id IS NOT NULL")),
        # Imported bank entries may wait without a category ("À classer").
        CheckConstraint("kind = 'standard' OR category_id IS NULL", name="category_kind"),
        ForeignKeyConstraint(["bank_account_id"], ["bank_accounts.id"], name="fk_wallet_transactions_bank_account", ondelete="SET NULL"),
        Index("uq_wallet_transactions_bank_ref", "bank_account_id", "bank_ref", unique=True, postgresql_where=text("bank_ref IS NOT NULL")),
        Index("ix_wallet_transactions_user_date", "user_id", "date", "id"),
        Index("ix_wallet_transactions_wallet_date", "wallet_id", "date", "id"),
        Index("ix_wallet_transactions_category_date", "category_id", "date", "id"),
        Index("uq_wallet_transactions_opening", "wallet_id", unique=True, postgresql_where=text("kind = 'opening_balance'")),
    )

    recurrence_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    wallet_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default=TransactionKind.STANDARD, server_default="standard")
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 2), nullable=False)
    date: Mapped[DateValue] = mapped_column(Date, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Set on entries that come from (or were matched with) the bank.
    bank_account_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    bank_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # As sent by the bank; read-only, used by search and rules.
    bank_communication: Mapped[str | None] = mapped_column(Text, nullable=True)
    counterparty_iban: Mapped[str | None] = mapped_column(String(34), nullable=True)
    # Both legs of a transfer share `transfer_id`; each knows the other leg's wallet.
    transfer_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    counterpart_wallet_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    # Imported next to several look-alikes: the user decides.
    possible_duplicate: Mapped[bool] = mapped_column(nullable=False, default=False, server_default="false")

    wallet: Mapped["Wallet"] = relationship(back_populates="transactions", foreign_keys=[wallet_id], lazy="raise")
    category: Mapped["Category | None"] = relationship(back_populates="transactions", foreign_keys=[category_id], lazy="raise")
