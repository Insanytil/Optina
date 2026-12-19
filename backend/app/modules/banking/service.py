"""Bank connections, account links and the import of bank entries."""

import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.bank import BankAccount, BankConnection, BankIgnoredEntry, CategoryRule, ConnectionStatus
from app.models.category import Category
from app.models.wallet import Wallet
from app.models.wallet_transaction import TransactionKind, WalletTransaction
from app.modules.banking.client import BankApiError, EnableBankingClient
from app.modules.banking.entries import Entry, account_iban, account_name, normalize_pattern, parse_entry, pick_balance, rule_for
from app.modules.banking.schemas import (BankAccountResponse, BankConnectionResponse, InboxItem, LinkAccount,
                                         RuleResponse, SyncResult)
from app.modules.transaction.schemas import TransactionResponse
from app.modules.wallet.repository.wallet_repository import WalletRepository
from app.modules.wallet.schemas import WalletCreate
from app.modules.wallet.services.wallet_service import WalletService

CONSENT_DAYS = 180
SYNC_EVERY = timedelta(hours=6)
# The sync button may not hammer the bank either.
MANUAL_SYNC_EVERY = timedelta(minutes=15)
MATCH_DAYS = 3
# Re-read a few days back: banks sometimes book late.
OVERLAP_DAYS = 10
DEFAULT_HISTORY_DAYS = 90


class BankingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def signed(type: str, amount: Decimal) -> Decimal:
    return amount if type == "income" else -amount


def now() -> datetime:
    return datetime.now(UTC)


class BankingService:
    def __init__(self, db: AsyncSession, client: EnableBankingClient | None = None):
        self.db = db
        self.client = client or EnableBankingClient()
        self.wallets = WalletRepository(db)
        # Set when the user is here and asked for the sync: tells the bank it is not a background read.
        self.psu: dict[str, str] | None = None

    # Connections -----------------------------------------------------------

    async def aspsps(self, country: str) -> list[dict]:
        return await self.client.aspsps(country)

    async def start(self, user_id: uuid.UUID, aspsp_name: str, country: str,
                    connection_id: uuid.UUID | None = None) -> str:
        """Sends the user to the bank; renews `connection_id` when given."""
        if connection_id:
            connection = await self._connection(user_id, connection_id)
            aspsp_name, country = connection.aspsp_name, connection.aspsp_country
        else:
            connection = BankConnection(user_id=user_id, aspsp_name=aspsp_name, aspsp_country=country,
                                        status=ConnectionStatus.PENDING)
            self.db.add(connection)
        connection.state = secrets.token_urlsafe(32)
        seconds = CONSENT_DAYS * 86400
        for aspsp in await self.client.aspsps(country):
            if aspsp.get("name") == aspsp_name and aspsp.get("maximum_consent_validity"):
                seconds = min(seconds, int(aspsp["maximum_consent_validity"]))
        # A margin: the bank refuses anything even a second past its maximum.
        url = await self.client.start_authorization(
            name=aspsp_name, country=country, state=connection.state,
            redirect_url=f"{settings.frontend_base_url.rstrip('/')}/banks/callback",
            valid_until=now() + timedelta(seconds=max(seconds - 3600, 3600)))
        await self.db.commit()
        return url

    async def complete(self, user_id: uuid.UUID, code: str, state: str) -> BankConnectionResponse:
        connection = await self.db.scalar(select(BankConnection).where(
            BankConnection.user_id == user_id, BankConnection.state == state))
        if connection is None:
            raise BankingError(404, "Ce retour de la banque ne correspond à aucune demande en cours.")
        session = await self.client.create_session(code)
        previous = connection.session_id
        connection.session_id = session["session_id"]
        connection.state = None
        connection.status = ConnectionStatus.ACTIVE
        until = (session.get("access") or {}).get("valid_until")
        connection.valid_until = datetime.fromisoformat(until.replace("Z", "+00:00")) if until else now() + timedelta(days=CONSENT_DAYS)
        known = list(await self.db.scalars(select(BankAccount).where(BankAccount.connection_id == connection.id)))
        for raw in session.get("accounts") or []:
            uid, iban = raw.get("uid"), account_iban(raw)
            # On renewal the bank issues new ids: keep links by IBAN.
            account = next((a for a in known if a.account_uid == uid or (iban and a.iban == iban)), None)
            if account is None:
                self.db.add(BankAccount(user_id=user_id, connection_id=connection.id, account_uid=uid,
                                        name=account_name(raw), iban=iban, currency=raw.get("currency") or "EUR"))
            else:
                account.account_uid, account.name = uid, account_name(raw)
        await self.db.commit()
        if previous and previous != connection.session_id:
            try:
                await self.client.delete_session(previous)
            except BankApiError:
                pass
        return await self._describe(connection)

    async def connections(self, user_id: uuid.UUID) -> list[BankConnectionResponse]:
        rows = await self.db.scalars(select(BankConnection).where(
            BankConnection.user_id == user_id, BankConnection.status != ConnectionStatus.PENDING)
            .order_by(BankConnection.created_at))
        return [await self._describe(connection) for connection in rows]

    async def remove(self, user_id: uuid.UUID, connection_id: uuid.UUID) -> None:
        connection = await self._connection(user_id, connection_id)
        if connection.session_id:
            try:
                await self.client.delete_session(connection.session_id)
            except BankApiError:
                pass
        await self.db.delete(connection)
        await self.db.commit()

    # Accounts ----------------------------------------------------------------

    async def link(self, user_id: uuid.UUID, account_id: uuid.UUID, payload: LinkAccount) -> BankAccountResponse:
        account = await self._account(user_id, account_id)
        if payload.wallet_id:
            wallet = await self.db.scalar(select(Wallet).where(Wallet.id == payload.wallet_id, Wallet.user_id == user_id))
            if wallet is None:
                raise BankingError(404, "Portefeuille introuvable.")
            taken = await self.db.scalar(select(BankAccount.id).where(
                BankAccount.wallet_id == wallet.id, BankAccount.id != account.id))
            if taken:
                raise BankingError(409, "Ce portefeuille suit déjà un autre compte bancaire.")
            last = await self.db.scalar(select(func.max(WalletTransaction.date)).where(
                WalletTransaction.wallet_id == wallet.id, WalletTransaction.kind == TransactionKind.STANDARD))
            start = payload.import_from or (last + timedelta(days=1) if last else date.today() - timedelta(days=DEFAULT_HISTORY_DAYS))
            account.wallet_id, account.import_from = wallet.id, start
            await self.db.commit()
        else:
            start = payload.import_from or date.today() - timedelta(days=DEFAULT_HISTORY_DAYS)
            # Opening balance so that, once imported, the wallet equals the bank.
            bank_balance = pick_balance(await self.client.balances(account.account_uid))
            raw = await self.client.transactions(account.account_uid, start)
            entries = [e for e in map(parse_entry, raw) if e and e.date >= start]
            opening = (bank_balance or Decimal("0.00")) - sum((signed(e.type, e.amount) for e in entries), Decimal("0.00"))
            wallet = await WalletService(self.db, self.wallets).create(user_id=user_id, payload=WalletCreate(
                name=payload.new_wallet_name, opening_date=start - timedelta(days=1), balance=opening))
            account = await self._account(user_id, account_id)
            account.wallet_id, account.import_from = wallet.id, start
            await self.db.commit()
            # Import what was just fetched: paging through years of history is slow.
            await self._sync_account(user_id, account, SyncResult(), prefetched=(bank_balance, raw))
            return await self._account_response(await self._account(user_id, account_id))
        await self.sync(user_id, force=True, account_id=account.id)
        return await self._account_response(await self._account(user_id, account_id))

    async def unlink(self, user_id: uuid.UUID, account_id: uuid.UUID) -> BankAccountResponse:
        account = await self._account(user_id, account_id)
        account.wallet_id = None
        await self.db.commit()
        return await self._account_response(account)

    async def adjust(self, user_id: uuid.UUID, account_id: uuid.UUID) -> TransactionResponse:
        """Adds an entry so the wallet matches the bank balance."""
        account = await self._account(user_id, account_id)
        response = await self._account_response(account)
        if not response.gap:
            raise BankingError(409, "Le portefeuille correspond déjà au solde bancaire.")
        await self.wallets.lock_many(user_id=user_id, wallet_ids=[account.wallet_id])
        entry = WalletTransaction(user_id=user_id, wallet_id=account.wallet_id, category_id=None,
                                  type="income" if response.gap > 0 else "expense", amount=abs(response.gap),
                                  date=date.today(), label="Ajustement du solde bancaire")
        self.db.add(entry)
        await self.wallets.adjust_balance(user_id=user_id, wallet_id=account.wallet_id, amount=response.gap)
        await self.db.flush()
        await self.db.refresh(entry)
        result = TransactionResponse.model_validate(entry)
        await self.db.commit()
        return result

    # Sync --------------------------------------------------------------------

    async def sync(self, user_id: uuid.UUID, force: bool = False, account_id: uuid.UUID | None = None,
                   manual: bool = False) -> SyncResult:
        """`force` ignores the 6 h spacing; `manual` (the sync button) still waits 15 min between reads."""
        result = SyncResult()
        query = (select(BankAccount, BankConnection).join(BankConnection, BankConnection.id == BankAccount.connection_id)
                 .where(BankAccount.user_id == user_id, BankAccount.wallet_id.is_not(None),
                        BankConnection.status == ConnectionStatus.ACTIVE))
        if account_id:
            query = query.where(BankAccount.id == account_id)
        for account, connection in (await self.db.execute(query)).all():
            if connection.valid_until and connection.valid_until <= now():
                connection.status = ConnectionStatus.EXPIRED
                await self.db.commit()
                result.errors.append(f"L'accord avec {connection.aspsp_name} a expiré.")
                continue
            wait = MANUAL_SYNC_EVERY if manual else None if force else SYNC_EVERY
            if wait and account.last_synced_at and now() - account.last_synced_at < wait:
                result.recent += 1
                continue
            try:
                await self._sync_account(user_id, account, result)
            except BankApiError as error:
                await self.db.rollback()
                if error.rate_limited:
                    result.errors.append(f"{connection.aspsp_name} limite le nombre d'accès à vos comptes : "
                                         "réessayez dans quelques heures. Rien n'est perdu.")
                    continue
                if error.status in (401, 403):
                    connection.status = ConnectionStatus.EXPIRED
                    await self.db.commit()
                result.errors.append(f"{connection.aspsp_name} : {error}")
        return result

    async def _sync_account(self, user_id: uuid.UUID, account: BankAccount, result: SyncResult,
                            prefetched: tuple[Decimal | None, list[dict]] | None = None) -> None:
        start = account.import_from or date.today() - timedelta(days=DEFAULT_HISTORY_DAYS)
        if account.last_synced_at:
            start = max(start, account.last_synced_at.date() - timedelta(days=OVERLAP_DAYS))
        if prefetched:
            balance, raw = prefetched
        else:
            balance = pick_balance(await self.client.balances(account.account_uid, self.psu))
            raw = await self.client.transactions(account.account_uid, start, self.psu)
        entries = [e for e in map(parse_entry, raw) if e and e.date >= (account.import_from or start)]
        await self.wallets.lock_many(user_id=user_id, wallet_ids=[account.wallet_id])
        known = set(await self.db.scalars(select(WalletTransaction.bank_ref).where(
            WalletTransaction.bank_account_id == account.id, WalletTransaction.bank_ref.is_not(None))))
        known |= set(await self.db.scalars(select(BankIgnoredEntry.bank_ref).where(
            BankIgnoredEntry.bank_account_id == account.id)))
        rules = [(r.pattern, r.category_id) for r in await self.db.scalars(
            select(CategoryRule).where(CategoryRule.user_id == user_id))]
        for entry in entries:
            if entry.ref in known:
                continue
            known.add(entry.ref)
            outcome = await self._import(user_id, account, entry, rules)
            setattr(result, outcome, getattr(result, outcome) + 1)
        if balance is not None:
            account.bank_balance, account.balance_at = balance, now()
        account.last_synced_at = now()
        result.accounts += 1
        await self.db.commit()

    async def _import(self, user_id: uuid.UUID, account: BankAccount, entry: Entry, rules) -> str:
        """Attaches the entry to a look-alike, or adds it. Returns the counter to bump."""
        candidates = await self._lookalikes(account.wallet_id, entry.type, entry.amount, entry.date)
        if len(candidates) == 1:
            match = candidates[0]
            match.bank_account_id, match.bank_ref, match.date = account.id, entry.ref, entry.date
            match.bank_communication, match.counterparty_iban = entry.communication, entry.counterparty_iban
            return "matched"
        self.db.add(WalletTransaction(
            user_id=user_id, wallet_id=account.wallet_id, category_id=rule_for(entry.search_text, rules),
            type=entry.type, amount=entry.amount, date=entry.date, label=entry.label,
            bank_communication=entry.communication, counterparty_iban=entry.counterparty_iban,
            bank_account_id=account.id, bank_ref=entry.ref, possible_duplicate=len(candidates) > 1))
        await self.wallets.adjust_balance(user_id=user_id, wallet_id=account.wallet_id, amount=signed(entry.type, entry.amount))
        return "to_review" if candidates else "imported"

    async def _lookalikes(self, wallet_id, type: str, amount: Decimal, when: date,
                          exclude: uuid.UUID | None = None) -> list[WalletTransaction]:
        query = select(WalletTransaction).where(
            WalletTransaction.wallet_id == wallet_id, WalletTransaction.bank_ref.is_(None),
            # A transfer leg entered by hand is matched with its bank entry like any movement.
            WalletTransaction.kind.in_((TransactionKind.STANDARD, TransactionKind.TRANSFER)), WalletTransaction.type == type,
            WalletTransaction.amount == amount,
            WalletTransaction.date.between(when - timedelta(days=MATCH_DAYS), when + timedelta(days=MATCH_DAYS)))
        if exclude:
            query = query.where(WalletTransaction.id != exclude)
        return list(await self.db.scalars(query.order_by(WalletTransaction.date)))

    # Review ------------------------------------------------------------------

    async def inbox(self, user_id: uuid.UUID, wallet_id: uuid.UUID | None = None) -> list[InboxItem]:
        query = select(WalletTransaction).where(
            WalletTransaction.user_id == user_id, WalletTransaction.kind == TransactionKind.STANDARD,
            (WalletTransaction.category_id.is_(None)) | WalletTransaction.possible_duplicate)
        if wallet_id:
            query = query.where(WalletTransaction.wallet_id == wallet_id)
        items = []
        for entry in await self.db.scalars(query.order_by(WalletTransaction.date.desc()).limit(200)):
            candidates = (await self._lookalikes(entry.wallet_id, entry.type, entry.amount, entry.date, entry.id)
                          if entry.possible_duplicate else [])
            items.append(InboxItem(transaction=TransactionResponse.model_validate(entry),
                                   candidates=[TransactionResponse.model_validate(c) for c in candidates]))
        return items

    async def merge(self, user_id: uuid.UUID, transaction_id: uuid.UUID, into: uuid.UUID) -> TransactionResponse:
        """The imported entry was a duplicate of `into`: keep `into`, give it the bank data."""
        imported = await self._transaction(user_id, transaction_id)
        target = await self._transaction(user_id, into)
        if not imported.bank_ref or target.bank_ref or target.wallet_id != imported.wallet_id or target.type != imported.type \
                or (target.kind == TransactionKind.TRANSFER and target.amount != imported.amount):
            raise BankingError(409, "Ces deux mouvements ne peuvent pas être fusionnés.")
        await self.wallets.lock_many(user_id=user_id, wallet_ids=[target.wallet_id])
        await self.wallets.adjust_balance(user_id=user_id, wallet_id=target.wallet_id,
                                          amount=signed(target.type, imported.amount - target.amount) - signed(imported.type, imported.amount))
        account_id, ref, when, amount = imported.bank_account_id, imported.bank_ref, imported.date, imported.amount
        communication, iban = imported.bank_communication, imported.counterparty_iban
        await self.db.delete(imported)
        await self.db.flush()
        target.bank_account_id, target.bank_ref, target.date, target.amount = account_id, ref, when, amount
        target.bank_communication, target.counterparty_iban = communication, iban
        await self.db.flush()
        await self.db.refresh(target)
        response = TransactionResponse.model_validate(target)
        await self.db.commit()
        return response

    async def keep(self, user_id: uuid.UUID, transaction_id: uuid.UUID) -> TransactionResponse:
        entry = await self._transaction(user_id, transaction_id)
        entry.possible_duplicate = False
        await self.db.flush()
        await self.db.refresh(entry)
        response = TransactionResponse.model_validate(entry)
        await self.db.commit()
        return response

    async def add_rule(self, user_id: uuid.UUID, pattern: str, category_id: uuid.UUID) -> RuleResponse:
        pattern = normalize_pattern(pattern)
        if not await self.db.scalar(select(Category.id).where(Category.id == category_id, Category.user_id == user_id)):
            raise BankingError(404, "Catégorie introuvable.")
        rule = await self.db.scalar(select(CategoryRule).where(CategoryRule.user_id == user_id, CategoryRule.pattern == pattern))
        if rule is None:
            rule = CategoryRule(user_id=user_id, pattern=pattern, category_id=category_id)
            self.db.add(rule)
        rule.category_id = category_id
        await self.db.flush()
        applied = (await self.db.execute(update(WalletTransaction).where(
            WalletTransaction.user_id == user_id, WalletTransaction.category_id.is_(None),
            WalletTransaction.kind == TransactionKind.STANDARD, WalletTransaction.bank_ref.is_not(None),
            or_(func.lower(WalletTransaction.label).contains(pattern),
                func.lower(WalletTransaction.bank_communication).contains(pattern),
                func.lower(WalletTransaction.counterparty_iban).contains(pattern)))
            .values(category_id=category_id))).rowcount
        response = RuleResponse(id=rule.id, pattern=rule.pattern, category_id=category_id, applied=applied or 0)
        await self.db.commit()
        return response

    async def rules(self, user_id: uuid.UUID) -> list[RuleResponse]:
        rows = await self.db.scalars(select(CategoryRule).where(CategoryRule.user_id == user_id).order_by(CategoryRule.pattern))
        return [RuleResponse.model_validate(rule) for rule in rows]

    async def delete_rule(self, user_id: uuid.UUID, rule_id: uuid.UUID) -> None:
        await self.db.execute(delete(CategoryRule).where(CategoryRule.id == rule_id, CategoryRule.user_id == user_id))
        await self.db.commit()

    # Helpers -----------------------------------------------------------------

    async def _connection(self, user_id, connection_id) -> BankConnection:
        connection = await self.db.scalar(select(BankConnection).where(
            BankConnection.id == connection_id, BankConnection.user_id == user_id))
        if connection is None:
            raise BankingError(404, "Connexion bancaire introuvable.")
        return connection

    async def _account(self, user_id, account_id) -> BankAccount:
        account = await self.db.scalar(select(BankAccount).where(
            BankAccount.id == account_id, BankAccount.user_id == user_id))
        if account is None:
            raise BankingError(404, "Compte bancaire introuvable.")
        return account

    async def _transaction(self, user_id, transaction_id) -> WalletTransaction:
        entry = await self.db.scalar(select(WalletTransaction).where(
            WalletTransaction.id == transaction_id, WalletTransaction.user_id == user_id).with_for_update())
        if entry is None:
            raise BankingError(404, "Mouvement introuvable.")
        return entry

    async def _account_response(self, account: BankAccount) -> BankAccountResponse:
        response = BankAccountResponse.model_validate(account)
        if account.wallet_id and account.bank_balance is not None:
            balance = await self.db.scalar(select(Wallet.balance).where(Wallet.id == account.wallet_id))
            if balance is not None:
                response.gap = account.bank_balance - balance
        return response

    async def _describe(self, connection: BankConnection) -> BankConnectionResponse:
        accounts = await self.db.scalars(select(BankAccount).where(BankAccount.connection_id == connection.id)
                                         .order_by(BankAccount.name))
        status = connection.status
        if status == ConnectionStatus.ACTIVE and connection.valid_until and connection.valid_until <= now():
            status = ConnectionStatus.EXPIRED
        return BankConnectionResponse(
            id=connection.id, aspsp_name=connection.aspsp_name, aspsp_country=connection.aspsp_country,
            status=status, valid_until=connection.valid_until,
            accounts=[await self._account_response(account) for account in accounts])
