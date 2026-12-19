"""Opt-in PostgreSQL tests for transfers, the consolidated forecast and the CSV export."""
import os
import unittest
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.base import Base
from app.models import Category, User, Wallet, WalletTransaction
from app.modules.category.repository.category_repository import CategoryRepository
from app.modules.recurrence.service import RecurrenceService
from app.modules.recurrence.schemas import RecurrenceCreate
from app.modules.transaction.exceptions import TransactionValidationError
from app.modules.transaction.export import export_csv
from app.modules.transaction.repository.transaction_repository import TransactionRepository
from app.modules.transaction.schemas import TransactionCreate, TransactionListParams, TransactionUpdate
from app.modules.transaction.services.transaction_service import TransactionService
from app.modules.transfer.schemas import TransferCreate, TransferLink, TransferUpdate
from app.modules.transfer.service import TransferError, TransferService
from app.modules.wallet.repository.wallet_repository import WalletRepository


@unittest.skipUnless(os.environ.get("RUN_POSTGRES_TESTS") == "1", "Set RUN_POSTGRES_TESTS=1 for isolated PostgreSQL integration tests")
class TransferPostgresTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.schema = "test_transfers_" + uuid4().hex
        self.engine = create_async_engine(settings.database_url, connect_args={"timeout": 5},
            execution_options={"schema_translate_map": {None: self.schema}})
        self.addAsyncCleanup(self.cleanup)
        async with self.engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.user_id, self.other_user = uuid4(), uuid4()
        self.current, self.savings, self.foreign, self.category_id = uuid4(), uuid4(), uuid4(), uuid4()
        async with self.sessions() as db:
            db.add_all([User(id=u, email=f"{u}@example.com", hashed_password="x", is_active=True, is_verified=True)
                        for u in (self.user_id, self.other_user)])
            await db.flush()
            db.add_all([Wallet(id=self.current, user_id=self.user_id, name="Courant", balance=Decimal("1000.00")),
                        Wallet(id=self.savings, user_id=self.user_id, name="Épargne", balance=Decimal("200.00")),
                        Wallet(id=self.foreign, user_id=self.other_user, name="Autre", balance=Decimal("0.00")),
                        Category(id=self.category_id, user_id=self.user_id, name="Divers", position=0)])
            await db.commit()

    async def cleanup(self):
        try:
            async with self.engine.begin() as connection:
                await connection.execute(text(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE'))
        finally:
            await self.engine.dispose()

    async def balances(self):
        async with self.sessions() as db:
            return dict((await db.execute(select(Wallet.id, Wallet.balance).where(Wallet.user_id == self.user_id))).all())

    def transfer(self, amount="300.00", **changes):
        values = dict(from_wallet_id=self.current, to_wallet_id=self.savings, amount=amount, date=date.today(), label="Épargne")
        values.update(changes)
        return TransferCreate(**values)

    async def movement(self, wallet_id, type, amount="50.00", when=None, **extra):
        async with self.sessions() as db:
            entry = WalletTransaction(user_id=self.user_id, wallet_id=wallet_id, category_id=self.category_id, type=type,
                                      amount=Decimal(amount), date=when or date.today(), label="Mouvement", **extra)
            db.add(entry)
            await WalletRepository(db).adjust_balance(user_id=self.user_id, wallet_id=wallet_id,
                                                      amount=Decimal(amount) * (1 if type == "income" else -1))
            await db.commit()
            return entry.id

    async def test_create_moves_balances_and_stays_out_of_statistics(self):
        async with self.sessions() as db:
            created = await TransferService(db).create(self.user_id, self.transfer())
        self.assertEqual((created.outgoing.type, created.incoming.type), ("expense", "income"))
        self.assertEqual(created.outgoing.counterpart_wallet_id, self.savings)
        self.assertEqual(await self.balances(), {self.current: Decimal("700.00"), self.savings: Decimal("500.00")})
        async with self.sessions() as db:
            repo = WalletRepository(db)
            summary = await repo.get_summary(user_id=self.user_id, wallet_id=self.current,
                                             date_from=date.today() - timedelta(days=1), date_to=date.today())
            self.assertEqual(summary[1:], (Decimal("0"), Decimal("0")))
            page = await TransactionService(db, TransactionRepository(db), repo, CategoryRepository(db)).list_for_user(
                user_id=self.user_id, params=TransactionListParams(kind="transfer"))
            self.assertEqual(page.pagination.total, 2)

    async def test_create_rejects_foreign_wallet(self):
        async with self.sessions() as db:
            with self.assertRaises(TransferError) as raised:
                await TransferService(db).create(self.user_id, self.transfer(to_wallet_id=self.foreign))
        self.assertEqual(raised.exception.status, 404)
        self.assertEqual(await self.balances(), {self.current: Decimal("1000.00"), self.savings: Decimal("200.00")})

    async def test_update_changes_both_legs_and_balances(self):
        async with self.sessions() as db:
            created = await TransferService(db).create(self.user_id, self.transfer())
        async with self.sessions() as db:
            updated = await TransferService(db).update(self.user_id, created.id, TransferUpdate(
                amount="100.00", date=date.today() - timedelta(days=2), label="Livret", note="ok"))
        self.assertEqual((updated.outgoing.amount, updated.incoming.label, updated.incoming.date),
                         (Decimal("100.00"), "Livret", date.today() - timedelta(days=2)))
        self.assertEqual(await self.balances(), {self.current: Decimal("900.00"), self.savings: Decimal("300.00")})

    async def test_bank_leg_locks_amount_and_survives_deletion(self):
        async with self.sessions() as db:
            created = await TransferService(db).create(self.user_id, self.transfer())
            leg = await db.get(WalletTransaction, created.outgoing.id)
            leg.bank_ref = "REF-1"
            await db.commit()
        async with self.sessions() as db:
            with self.assertRaises(TransferError):
                await TransferService(db).update(self.user_id, created.id, TransferUpdate(amount="1.00", date=date.today(), label="x"))
        async with self.sessions() as db:
            await TransferService(db).delete(self.user_id, created.id)
        async with self.sessions() as db:
            rows = list(await db.scalars(select(WalletTransaction).where(WalletTransaction.user_id == self.user_id)))
        self.assertEqual([(r.id, r.kind, r.category_id, r.transfer_id) for r in rows], [(created.outgoing.id, "standard", None, None)])
        # Only the manual leg was undone: the bank entry keeps its effect.
        self.assertEqual(await self.balances(), {self.current: Decimal("700.00"), self.savings: Decimal("200.00")})

    async def test_delete_manual_transfer_restores_balances(self):
        async with self.sessions() as db:
            created = await TransferService(db).create(self.user_id, self.transfer())
        async with self.sessions() as db:
            await TransferService(db).delete(self.user_id, created.id)
        self.assertEqual(await self.balances(), {self.current: Decimal("1000.00"), self.savings: Decimal("200.00")})

    async def test_link_pairs_two_movements_and_clears_categories(self):
        out_id = await self.movement(self.current, "expense", when=date.today() - timedelta(days=1), possible_duplicate=True)
        in_id = await self.movement(self.savings, "income")
        await self.movement(self.savings, "income", amount="51.00")
        async with self.sessions() as db:
            candidates = await TransferService(db).candidates(self.user_id, out_id)
        self.assertEqual([c.id for c in candidates], [in_id])
        async with self.sessions() as db:
            linked = await TransferService(db).link(self.user_id, TransferLink(transaction_id=out_id, counterpart_id=in_id))
        self.assertEqual((linked.outgoing.id, linked.incoming.id), (out_id, in_id))
        self.assertIsNone(linked.outgoing.category_id)
        self.assertFalse(linked.outgoing.possible_duplicate)
        self.assertEqual(await self.balances(), {self.current: Decimal("950.00"), self.savings: Decimal("301.00")})

    async def test_link_creates_missing_leg(self):
        income_id = await self.movement(self.savings, "income")
        async with self.sessions() as db:
            linked = await TransferService(db).link(self.user_id, TransferLink(transaction_id=income_id, wallet_id=self.current))
        self.assertEqual((linked.incoming.id, linked.outgoing.wallet_id), (income_id, self.current))
        self.assertEqual(await self.balances(), {self.current: Decimal("950.00"), self.savings: Decimal("250.00")})

    async def test_link_rejects_mismatched_movements(self):
        a = await self.movement(self.current, "expense")
        b = await self.movement(self.savings, "income", amount="20.00")
        async with self.sessions() as db:
            with self.assertRaises(TransferError):
                await TransferService(db).link(self.user_id, TransferLink(transaction_id=a, counterpart_id=b))

    async def test_transaction_routes_refuse_transfer_legs(self):
        async with self.sessions() as db:
            created = await TransferService(db).create(self.user_id, self.transfer())
        async with self.sessions() as db:
            service = TransactionService(db, TransactionRepository(db), WalletRepository(db), CategoryRepository(db))
            with self.assertRaises(TransactionValidationError):
                await service.delete(user_id=self.user_id, transaction_id=created.outgoing.id)
            with self.assertRaises(TransactionValidationError):
                await service.update(user_id=self.user_id, transaction_id=created.outgoing.id, payload=TransactionUpdate(
                    wallet_id=self.current, category_id=self.category_id, type="expense", amount="1.00", date=date.today(), label="x"))

    async def test_wallet_with_transfer_cannot_be_deleted(self):
        async with self.sessions() as db:
            await TransferService(db).create(self.user_id, self.transfer())
        async with self.sessions() as db:
            self.assertTrue(await WalletRepository(db).has_transactions(user_id=self.user_id, wallet_id=self.savings))

    async def test_consolidated_forecast_sums_wallets_and_rules(self):
        tomorrow = date.today() + timedelta(days=1)
        async with self.sessions() as db:
            service = RecurrenceService(db)
            for wallet_id, type, amount in ((self.current, "expense", "40.00"), (self.savings, "income", "15.00")):
                await service.save(self.user_id, RecurrenceCreate(wallet_id=wallet_id, category_id=self.category_id, label="R",
                    type=type, amount=amount, frequency_unit="year", interval=1, start_date=tomorrow))
        async with self.sessions() as db:
            forecast = await RecurrenceService(db).forecast(self.user_id, None, 3)
        self.assertEqual(forecast.current_balance, Decimal("1200.00"))
        self.assertEqual({o.wallet_id for o in forecast.occurrences}, {self.current, self.savings})
        self.assertEqual(forecast.months[-1].closing_balance, Decimal("1175.00"))

    async def test_export_lists_movements_in_date_order(self):
        await self.movement(self.current, "expense", amount="12.50", when=date.today() - timedelta(days=3), note="=SUM(A1)")
        async with self.sessions() as db:
            await TransferService(db).create(self.user_id, self.transfer())
        async with self.sessions() as db:
            name, content = await export_csv(db, self.user_id, TransactionListParams(wallet_id=self.current))
        self.assertEqual(name, "optina-courant.csv")
        lines = content.lstrip("\ufeff").splitlines()
        self.assertEqual(lines[0].split(";")[:3], ["Date", "Portefeuille", "Type"])
        self.assertIn("Dépense;Divers;Mouvement;-12,50;'=SUM(A1)", lines[1])
        self.assertIn("Virement sortant;→ Épargne;Épargne;-300,00", lines[2])
