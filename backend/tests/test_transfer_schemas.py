import unittest
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from pydantic import ValidationError

from app.modules.transaction.export import amount, category_paths, cell, filename
from app.modules.transfer.schemas import TransferCreate, TransferLink


class TransferSchemaTests(unittest.TestCase):
    def test_wallets_must_differ(self):
        wallet = uuid4()
        with self.assertRaises(ValidationError):
            TransferCreate(from_wallet_id=wallet, to_wallet_id=wallet, amount="1", date=date.today(), label="x")

    def test_future_date_is_refused(self):
        with self.assertRaises(ValidationError):
            TransferCreate(from_wallet_id=uuid4(), to_wallet_id=uuid4(), amount="1", date=date.today() + timedelta(days=1), label="x")

    def test_link_needs_exactly_one_target(self):
        for extra in ({}, {"counterpart_id": uuid4(), "wallet_id": uuid4()}):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                TransferLink(transaction_id=uuid4(), **extra)
        TransferLink(transaction_id=uuid4(), wallet_id=uuid4())


class ExportHelperTests(unittest.TestCase):
    def test_formula_cells_are_neutralised(self):
        self.assertEqual([cell(v) for v in ("=1+1", "-x", "@a", "ok", None)], ["'=1+1", "'-x", "'@a", "ok", ""])

    def test_amounts_are_signed_with_decimal_comma(self):
        self.assertEqual((amount("expense", Decimal("12.5")), amount("income", Decimal("3"))), ("-12,50", "3,00"))

    def test_category_paths_follow_parents(self):
        root, child = SimpleNamespace(id=1, parent_id=None, name="Maison"), SimpleNamespace(id=2, parent_id=1, name="Énergie")
        self.assertEqual(category_paths([child, root])[2], "Maison › Énergie")

    def test_file_name_is_ascii(self):
        self.assertEqual(filename("Compte Épargne", date(2026, 1, 1), date(2026, 1, 31)), "optina-compte-epargne-2026-01-01-2026-01-31.csv")
        self.assertEqual(filename(None, None, None), "optina-tous.csv")
