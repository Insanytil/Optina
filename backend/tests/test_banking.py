import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.modules.banking import client as client_module
from app.modules.banking.client import BankApiError, EnableBankingClient
from app.modules.banking.entries import normalize_pattern, parse_entry, pick_balance, rule_for
from app.modules.banking.service import BankingService

RAW = {
    "transaction_id": "tx-1",
    "transaction_amount": {"amount": "78.32", "currency": "EUR"},
    "credit_debit_indicator": "DBIT",
    "status": "BOOK",
    "booking_date": "2026-11-21",
    "creditor": {"name": "LIDL 2034 BRUXELLES"},
    "remittance_information": ["Carte 1234"],
}


class EntryTests(unittest.TestCase):
    def test_booked_debit_becomes_an_expense(self):
        entry = parse_entry(RAW)
        self.assertEqual((entry.ref, entry.type, entry.amount, entry.date, entry.label),
                         ("tx-1", "expense", Decimal("78.32"), date(2026, 11, 21), "LIDL 2034 BRUXELLES"))

    def test_credit_uses_the_debtor_name(self):
        entry = parse_entry({**RAW, "credit_debit_indicator": "CRDT", "debtor": {"name": "Employeur SA"}})
        self.assertEqual((entry.type, entry.label), ("income", "Employeur SA"))

    def test_pending_and_empty_entries_are_skipped(self):
        self.assertIsNone(parse_entry({**RAW, "status": "PDNG"}))
        self.assertIsNone(parse_entry({**RAW, "transaction_amount": {"amount": "0"}}))
        self.assertIsNone(parse_entry({k: v for k, v in RAW.items() if k != "booking_date"}))

    def test_entries_without_id_get_a_stable_reference(self):
        raw = {k: v for k, v in RAW.items() if k != "transaction_id"}
        self.assertEqual(parse_entry(raw).ref, parse_entry(dict(raw)).ref)
        self.assertTrue(parse_entry(raw).ref.startswith("h:"))
        self.assertEqual(parse_entry({**raw, "entry_reference": "ref-9"}).ref, "ref-9")

    def test_label_falls_back_to_remittance(self):
        entry = parse_entry({**RAW, "creditor": None, "remittance_information": ["  Virement ", "loyer"]})
        self.assertEqual(entry.label, "Virement loyer")

    def test_balance_prefers_booked_types(self):
        balances = [
            {"balance_type": "ITAV", "balance_amount": {"amount": "10.00"}},
            {"balance_type": "CLBD", "balance_amount": {"amount": "1207.44"}},
        ]
        self.assertEqual(pick_balance(balances), Decimal("1207.44"))
        self.assertIsNone(pick_balance([]))

    def test_longest_rule_wins(self):
        food, drinks = uuid4(), uuid4()
        rules = [(normalize_pattern("Lidl"), food), (normalize_pattern("lidl  bar"), drinks)]
        self.assertEqual(rule_for("LIDL 2034 BRUXELLES", rules), food)
        self.assertEqual(rule_for("Lidl Bar Ixelles", rules), drinks)
        self.assertIsNone(rule_for("Delhaize", rules))


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()).decode()
        self.public = key.public_key()
        patcher = patch.object(client_module, "_private_key", return_value=self.pem)
        patcher.start()
        self.addCleanup(patcher.stop)
        settings_patch = patch.object(client_module.settings, "enable_banking_app_id", "app-123")
        settings_patch.start()
        self.addCleanup(settings_patch.stop)

    async def test_requests_are_signed_for_the_application(self):
        seen = {}

        def handler(request):
            token = request.headers["Authorization"].removeprefix("Bearer ")
            seen["header"] = jwt.get_unverified_header(token)
            seen["claims"] = jwt.decode(token, self.public, algorithms=["RS256"], audience="api.enablebanking.com")
            return httpx.Response(200, json={"aspsps": [{"name": "Mock ASPSP", "country": "BE"}]})

        banks = await EnableBankingClient(httpx.MockTransport(handler)).aspsps("BE")
        self.assertEqual(banks[0]["name"], "Mock ASPSP")
        self.assertEqual(seen["header"]["kid"], "app-123")
        self.assertEqual(seen["claims"]["iss"], "enablebanking.com")

    async def test_transactions_follow_continuation_keys(self):
        pages = iter([{"transactions": [RAW], "continuation_key": "k2"}, {"transactions": [{**RAW, "transaction_id": "tx-2"}]}])
        keys = []

        def handler(request):
            keys.append(request.url.params.get("continuation_key"))
            return httpx.Response(200, json=next(pages))

        items = await EnableBankingClient(httpx.MockTransport(handler)).transactions("acc", date(2026, 11, 1))
        self.assertEqual([item["transaction_id"] for item in items], ["tx-1", "tx-2"])
        self.assertEqual(keys, [None, "k2"])

    async def test_errors_carry_the_bank_message(self):
        transport = httpx.MockTransport(lambda request: httpx.Response(422, json={"message": "Wrong ASPSP"}))
        with self.assertRaises(BankApiError) as caught:
            await EnableBankingClient(transport).aspsps("BE")
        self.assertEqual((caught.exception.status, str(caught.exception)), (422, "Wrong ASPSP"))


class ImportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = MagicMock()
        self.service = BankingService(self.db, client=MagicMock())
        self.service.wallets = MagicMock(adjust_balance=AsyncMock())
        self.account = SimpleNamespace(id=uuid4(), wallet_id=uuid4())
        self.entry = parse_entry(RAW)

    async def test_single_lookalike_is_matched_without_touching_the_balance(self):
        existing = SimpleNamespace(bank_account_id=None, bank_ref=None, date=date(2026, 11, 20))
        self.service._lookalikes = AsyncMock(return_value=[existing])
        outcome = await self.service._import(uuid4(), self.account, self.entry, [])
        self.assertEqual(outcome, "matched")
        self.assertEqual((existing.bank_ref, existing.date), ("tx-1", date(2026, 11, 21)))
        self.service.wallets.adjust_balance.assert_not_awaited()
        self.db.add.assert_not_called()

    async def test_new_entry_gets_the_rule_category_and_moves_the_balance(self):
        category = uuid4()
        self.service._lookalikes = AsyncMock(return_value=[])
        outcome = await self.service._import(uuid4(), self.account, self.entry, [("lidl", category)])
        added = self.db.add.call_args.args[0]
        self.assertEqual((outcome, added.category_id, added.possible_duplicate), ("imported", category, False))
        self.assertEqual(self.service.wallets.adjust_balance.await_args.kwargs["amount"], Decimal("-78.32"))

    async def test_several_lookalikes_are_flagged_for_review(self):
        self.service._lookalikes = AsyncMock(return_value=[SimpleNamespace(), SimpleNamespace()])
        outcome = await self.service._import(uuid4(), self.account, self.entry, [])
        self.assertEqual(outcome, "to_review")
        self.assertTrue(self.db.add.call_args.args[0].possible_duplicate)


if __name__ == "__main__":
    unittest.main()


class BankDetailsTests(unittest.TestCase):
    def test_communication_and_counterparty_iban_are_kept(self):
        entry = parse_entry({**RAW, "remittance_information": ["Loyer ", " novembre"],
                             "creditor_account": {"iban": "be71 0961 2345 6769"}})
        self.assertEqual(entry.label, "LIDL 2034 BRUXELLES")
        self.assertEqual(entry.communication, "Loyer novembre")
        self.assertEqual(entry.counterparty_iban, "BE71096123456769")

    def test_income_takes_the_debtor_account(self):
        entry = parse_entry({**RAW, "credit_debit_indicator": "CRDT", "debtor": {"name": "Papa"},
                             "debtor_account": {"iban": "BE02123456789012"}, "creditor_account": {"iban": "BE99"}})
        self.assertEqual(entry.counterparty_iban, "BE02123456789012")

    def test_rules_see_communication_and_iban(self):
        entry = parse_entry({**RAW, "creditor": {"name": "Enola Gailliez"}, "remittance_information": ["Loyer novembre"],
                             "creditor_account": {"iban": "BE11000000000011"}})
        rules = [("enola", "family"), ("loyer", "rent"), ("be11000000000011", "by-iban")]
        self.assertEqual(rule_for(entry.search_text, rules), "by-iban")
        self.assertEqual(rule_for(entry.search_text, rules[:2]), "rent")


class AccessLimitTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        patcher = patch.object(client_module, "_token", return_value="t")
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_rate_limit_is_recognised_by_status_or_code(self):
        for response in (httpx.Response(429, json={"message": "Too many"}),
                         httpx.Response(400, json={"message": "Limit", "error": "ASPSP_RATE_LIMIT_EXCEEDED"})):
            with self.assertRaises(BankApiError) as caught:
                await EnableBankingClient(httpx.MockTransport(lambda request, r=response: r)).balances("acc")
            self.assertTrue(caught.exception.rate_limited)

    async def test_psu_headers_reach_the_bank(self):
        seen = []

        def handler(request):
            seen.append(request.headers.get("Psu-Ip-Address"))
            return httpx.Response(200, json={"transactions": []})

        await EnableBankingClient(httpx.MockTransport(handler)).transactions(
            "acc", date(2026, 11, 1), {"Psu-Ip-Address": "203.0.113.9"})
        self.assertEqual(seen, ["203.0.113.9"])

    def _service_with(self, account, connection):
        db = MagicMock(commit=AsyncMock(), rollback=AsyncMock())
        db.execute = AsyncMock(return_value=MagicMock(all=lambda: [(account, connection)]))
        service = BankingService(db, client=MagicMock())
        service._sync_account = AsyncMock()
        return service

    async def test_sync_button_waits_fifteen_minutes(self):
        from datetime import UTC, datetime, timedelta
        account = SimpleNamespace(id=uuid4(), last_synced_at=datetime.now(UTC) - timedelta(minutes=5))
        connection = SimpleNamespace(valid_until=None, status="active", aspsp_name="Belfius")
        service = self._service_with(account, connection)
        result = await service.sync(uuid4(), force=True, manual=True)
        self.assertEqual(result.recent, 1)
        service._sync_account.assert_not_awaited()
        account.last_synced_at -= timedelta(minutes=15)
        await service.sync(uuid4(), force=True, manual=True)
        service._sync_account.assert_awaited_once()

    async def test_rate_limit_never_expires_the_consent(self):
        account = SimpleNamespace(id=uuid4(), last_synced_at=None)
        connection = SimpleNamespace(valid_until=None, status="active", aspsp_name="Belfius")
        service = self._service_with(account, connection)
        service._sync_account = AsyncMock(side_effect=BankApiError(429, "Too many"))
        result = await service.sync(uuid4(), force=True)
        self.assertEqual(connection.status, "active")
        self.assertIn("limite le nombre d'accès", result.errors[0])


class PsuHeaderTests(unittest.TestCase):
    def _request(self, client_ip, forwarded=None):
        from starlette.requests import Request
        headers = [(b"user-agent", b"Firefox"), (b"accept-language", b"fr-BE")]
        if forwarded:
            headers.append((b"x-forwarded-for", forwarded.encode()))
        return Request({"type": "http", "headers": headers, "client": (client_ip, 1234)})

    def test_private_addresses_send_nothing(self):
        from app.modules.banking.router import psu_headers
        self.assertIsNone(psu_headers(self._request("127.0.0.1")))
        self.assertIsNone(psu_headers(self._request("100.101.102.103")))  # Tailscale

    def test_public_address_describes_the_present_user(self):
        from app.modules.banking.router import psu_headers
        headers = psu_headers(self._request("127.0.0.1", forwarded="81.240.10.20, 10.0.0.1"))
        self.assertEqual(headers, {"Psu-Ip-Address": "81.240.10.20", "Psu-User-Agent": "Firefox",
                                   "Psu-Accept-language": "fr-BE"})
