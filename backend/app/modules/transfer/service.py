"""Transfers: two legs (expense on the source, income on the destination) sharing a transfer id.

Legs use kind='transfer', so every statistic that keeps kind='standard' ignores them,
while balances (sums of all movements) follow them like any other movement."""
import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.wallet_transaction import TransactionKind, TransactionType, WalletTransaction
from app.modules.transaction.schemas import TransactionResponse
from app.modules.transfer.schemas import TransferCreate, TransferLink, TransferResponse, TransferUpdate
from app.modules.wallet.repository.wallet_repository import WalletRepository

# How far apart two bank entries of one transfer may be booked.
CANDIDATE_DAYS = 5


class TransferError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def signed(type: str, amount: Decimal) -> Decimal:
    return amount if type == TransactionType.INCOME else -amount


def response(outgoing: WalletTransaction, incoming: WalletTransaction) -> TransferResponse:
    return TransferResponse(id=outgoing.transfer_id, amount=outgoing.amount, label=outgoing.label, note=outgoing.note,
                            outgoing=TransactionResponse.model_validate(outgoing),
                            incoming=TransactionResponse.model_validate(incoming))


class TransferService:
    def __init__(self, db: AsyncSession, wallets: WalletRepository | None = None):
        self.db = db
        self.wallets = wallets or WalletRepository(db)

    # Reads -------------------------------------------------------------------

    async def get(self, user_id: uuid.UUID, transfer_id: uuid.UUID) -> TransferResponse:
        return response(*await self._legs(user_id, transfer_id))

    async def candidates(self, user_id: uuid.UUID, transaction_id: uuid.UUID) -> list[TransactionResponse]:
        entry = await self._transaction(user_id, transaction_id, for_update=False)
        self._check_convertible(entry)
        rows = await self.db.scalars(select(WalletTransaction).where(
            WalletTransaction.user_id == user_id, WalletTransaction.wallet_id != entry.wallet_id,
            WalletTransaction.kind == TransactionKind.STANDARD, WalletTransaction.recurrence_id.is_(None),
            WalletTransaction.type != entry.type, WalletTransaction.amount == entry.amount,
            WalletTransaction.date.between(entry.date - timedelta(days=CANDIDATE_DAYS), entry.date + timedelta(days=CANDIDATE_DAYS)))
            .order_by(func.abs(WalletTransaction.date - entry.date), WalletTransaction.date, WalletTransaction.id).limit(20))
        return [TransactionResponse.model_validate(row) for row in rows]

    # Writes ------------------------------------------------------------------

    async def create(self, user_id: uuid.UUID, payload: TransferCreate) -> TransferResponse:
        return await self._write(self._create(user_id, payload))

    async def update(self, user_id: uuid.UUID, transfer_id: uuid.UUID, payload: TransferUpdate) -> TransferResponse:
        return await self._write(self._update(user_id, transfer_id, payload))

    async def delete(self, user_id: uuid.UUID, transfer_id: uuid.UUID) -> None:
        await self._write(self._delete(user_id, transfer_id))

    async def link(self, user_id: uuid.UUID, payload: TransferLink) -> TransferResponse:
        return await self._write(self._link(user_id, payload))

    async def _write(self, operation):
        try:
            result = await operation
            await self.db.commit()
            return result
        except (IntegrityError, DataError):
            await self.db.rollback()
            raise TransferError(409, "Impossible d'enregistrer ce virement : une référence a changé ou un solde dépasse le montant autorisé.") from None
        except Exception:
            await self.db.rollback()
            raise

    async def _create(self, user_id, payload: TransferCreate) -> TransferResponse:
        await self._lock_wallets(user_id, [payload.from_wallet_id, payload.to_wallet_id])
        transfer_id = uuid.uuid4()
        common = dict(user_id=user_id, kind=TransactionKind.TRANSFER, transfer_id=transfer_id, amount=payload.amount,
                      date=payload.date, label=payload.label, note=payload.note)
        outgoing = WalletTransaction(wallet_id=payload.from_wallet_id, counterpart_wallet_id=payload.to_wallet_id,
                                     type=TransactionType.EXPENSE, **common)
        incoming = WalletTransaction(wallet_id=payload.to_wallet_id, counterpart_wallet_id=payload.from_wallet_id,
                                     type=TransactionType.INCOME, **common)
        self.db.add_all([outgoing, incoming])
        await self.wallets.adjust_balance(user_id=user_id, wallet_id=payload.from_wallet_id, amount=-payload.amount)
        await self.wallets.adjust_balance(user_id=user_id, wallet_id=payload.to_wallet_id, amount=payload.amount)
        return await self._respond(outgoing, incoming)

    async def _update(self, user_id, transfer_id, payload: TransferUpdate) -> TransferResponse:
        outgoing, incoming = await self._legs(user_id, transfer_id, for_update=True)
        from_bank = any(leg.bank_ref for leg in (outgoing, incoming))
        # Bank legs keep their own booking dates (they may differ by a day or two).
        if from_bank and payload.amount != outgoing.amount:
            raise TransferError(409, "Ce virement vient de votre banque : son montant ne peut pas changer.")
        await self._lock_wallets(user_id, [outgoing.wallet_id, incoming.wallet_id])
        delta = payload.amount - outgoing.amount
        if delta:
            await self.wallets.adjust_balance(user_id=user_id, wallet_id=outgoing.wallet_id, amount=-delta)
            await self.wallets.adjust_balance(user_id=user_id, wallet_id=incoming.wallet_id, amount=delta)
        for leg in (outgoing, incoming):
            leg.amount, leg.label, leg.note = payload.amount, payload.label, payload.note
            if not from_bank:
                leg.date = payload.date
        return await self._respond(outgoing, incoming)

    async def _delete(self, user_id, transfer_id) -> None:
        legs = await self._legs(user_id, transfer_id, for_update=True)
        await self._lock_wallets(user_id, [leg.wallet_id for leg in legs])
        for leg in legs:
            if leg.bank_ref:
                # The bank entry stays: it goes back to the review inbox, uncategorized.
                leg.kind, leg.transfer_id, leg.counterpart_wallet_id = TransactionKind.STANDARD, None, None
            else:
                await self.wallets.adjust_balance(user_id=user_id, wallet_id=leg.wallet_id, amount=-signed(leg.type, leg.amount))
                await self.db.delete(leg)
        await self.db.flush()

    async def _link(self, user_id, payload: TransferLink) -> TransferResponse:
        entry = await self._transaction(user_id, payload.transaction_id)
        self._check_convertible(entry)
        transfer_id = uuid.uuid4()
        if payload.counterpart_id is not None:
            other = await self._transaction(user_id, payload.counterpart_id)
            self._check_convertible(other)
            if other.id == entry.id or other.wallet_id == entry.wallet_id or other.type == entry.type or other.amount != entry.amount:
                raise TransferError(409, "Ces deux mouvements ne forment pas un virement : il faut deux portefeuilles, "
                                         "des sens opposés et le même montant.")
            await self._lock_wallets(user_id, [entry.wallet_id, other.wallet_id])
            other.kind, other.transfer_id, other.counterpart_wallet_id = TransactionKind.TRANSFER, transfer_id, entry.wallet_id
            other.category_id, other.possible_duplicate = None, False
        else:
            if payload.wallet_id == entry.wallet_id:
                raise TransferError(409, "Choisissez un autre portefeuille que celui du mouvement.")
            await self._lock_wallets(user_id, [entry.wallet_id, payload.wallet_id])
            other = WalletTransaction(user_id=user_id, wallet_id=payload.wallet_id, counterpart_wallet_id=entry.wallet_id,
                                      transfer_id=transfer_id, kind=TransactionKind.TRANSFER, amount=entry.amount,
                                      date=entry.date, label=entry.label, note=entry.note,
                                      type=TransactionType.INCOME if entry.type == TransactionType.EXPENSE else TransactionType.EXPENSE)
            self.db.add(other)
            await self.wallets.adjust_balance(user_id=user_id, wallet_id=payload.wallet_id, amount=signed(other.type, other.amount))
        entry.kind, entry.transfer_id, entry.counterpart_wallet_id = TransactionKind.TRANSFER, transfer_id, other.wallet_id
        entry.category_id, entry.possible_duplicate = None, False
        outgoing, incoming = (entry, other) if entry.type == TransactionType.EXPENSE else (other, entry)
        return await self._respond(outgoing, incoming)

    # Helpers -----------------------------------------------------------------

    async def _respond(self, outgoing, incoming) -> TransferResponse:
        await self.db.flush()
        # Refresh SQL-generated timestamps without implicit async lazy loads.
        await self.db.refresh(outgoing)
        await self.db.refresh(incoming)
        return response(outgoing, incoming)

    async def _lock_wallets(self, user_id, wallet_ids) -> None:
        expected = set(wallet_ids)
        found = await self.wallets.lock_many(user_id=user_id, wallet_ids=sorted(expected))
        if {wallet.id for wallet in found} != expected:
            raise TransferError(404, "Portefeuille introuvable.")

    async def _transaction(self, user_id, transaction_id, for_update=True) -> WalletTransaction:
        query = select(WalletTransaction).where(WalletTransaction.user_id == user_id, WalletTransaction.id == transaction_id)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        entry = await self.db.scalar(query)
        if entry is None:
            raise TransferError(404, "Mouvement introuvable.")
        return entry

    async def _legs(self, user_id, transfer_id, for_update=False) -> tuple[WalletTransaction, WalletTransaction]:
        query = select(WalletTransaction).where(WalletTransaction.user_id == user_id, WalletTransaction.transfer_id == transfer_id)
        if for_update:
            query = query.order_by(WalletTransaction.id).with_for_update().execution_options(populate_existing=True)
        legs = {leg.type: leg for leg in await self.db.scalars(query)}
        if set(legs) != {TransactionType.EXPENSE, TransactionType.INCOME}:
            raise TransferError(404, "Virement introuvable.")
        return legs[TransactionType.EXPENSE], legs[TransactionType.INCOME]

    @staticmethod
    def _check_convertible(entry: WalletTransaction) -> None:
        if entry.kind != TransactionKind.STANDARD:
            raise TransferError(409, "Seul un mouvement ordinaire peut devenir un virement.")
        if entry.recurrence_id is not None:
            raise TransferError(409, "Un mouvement généré par une récurrence ne peut pas devenir un virement.")
