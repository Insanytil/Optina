"""Bank connections made through Enable Banking (PSD2)."""

import uuid
from datetime import date as DateValue, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_entity import BaseEntity


class ConnectionStatus(StrEnum):
    # Sent to the bank, waiting for the user's consent.
    PENDING = "pending"
    ACTIVE = "active"
    EXPIRED = "expired"


class BankConnection(BaseEntity):
    """One consent given at one bank; it covers one or more accounts."""

    __tablename__ = "bank_connections"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_bank_connections_owner"),
        CheckConstraint("status IN ('pending', 'active', 'expired')", name="valid_status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    aspsp_name: Mapped[str] = mapped_column(String(255), nullable=False)
    aspsp_country: Mapped[str] = mapped_column(String(2), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ConnectionStatus.PENDING)
    # Random value sent to the bank and checked on the way back.
    state: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    session_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BankAccount(BaseEntity):
    """A bank account of a connection, optionally linked to a wallet."""

    __tablename__ = "bank_accounts"
    __table_args__ = (
        UniqueConstraint("connection_id", "account_uid", name="uq_bank_accounts_uid"),
        UniqueConstraint("id", "user_id", name="uq_bank_accounts_owner"),
        # One wallet follows at most one bank account.
        UniqueConstraint("wallet_id", name="uq_bank_accounts_wallet"),
        ForeignKeyConstraint(["connection_id", "user_id"], ["bank_connections.id", "bank_connections.user_id"],
                             name="fk_bank_accounts_connection_owner", ondelete="CASCADE"),
        # Ownership of the wallet is checked by the service when linking.
        ForeignKeyConstraint(["wallet_id"], ["wallets.id"], name="fk_bank_accounts_wallet", ondelete="SET NULL"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    connection_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    # Enable Banking's id for the account inside the session.
    account_uid: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    iban: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    # First day imported; nothing earlier is fetched.
    import_from: Mapped[DateValue | None] = mapped_column(Date, nullable=True)
    bank_balance: Mapped[Decimal | None] = mapped_column(Numeric(19, 2), nullable=True)
    balance_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BankIgnoredEntry(BaseEntity):
    """A bank entry the user deleted; later syncs must not bring it back."""

    __tablename__ = "bank_ignored_entries"
    __table_args__ = (UniqueConstraint("bank_account_id", "bank_ref", name="uq_bank_ignored_entries_ref"),)

    bank_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False)
    bank_ref: Mapped[str] = mapped_column(String(255), nullable=False)


class CategoryRule(BaseEntity):
    """Imported labels containing `pattern` get `category_id`."""

    __tablename__ = "category_rules"
    __table_args__ = (
        UniqueConstraint("user_id", "pattern", name="uq_category_rules_pattern"),
        ForeignKeyConstraint(["category_id", "user_id"], ["categories.id", "categories.user_id"],
                             name="fk_category_rules_category_owner", ondelete="CASCADE"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    pattern: Mapped[str] = mapped_column(String(100), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
