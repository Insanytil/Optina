"""Pure helpers turning Enable Banking payloads into Optina values."""

import hashlib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

# Preferred balance types, most trustworthy first (ISO 20022 codes).
BALANCE_ORDER = ("CLBD", "ITBD", "CLAV", "ITAV", "XPCD", "OPBD")


@dataclass(frozen=True)
class Entry:
    ref: str
    type: str  # "income" or "expense"
    amount: Decimal
    date: date
    label: str
    communication: str | None = None
    counterparty_iban: str | None = None

    @property
    def search_text(self) -> str:
        """Everything a rule may recognise: name, communication and IBAN."""
        return " ".join(part for part in (self.label, self.communication, self.counterparty_iban) if part)


def _first(*values):
    return next((value for value in values if value), None)


def parse_entry(raw: dict) -> Entry | None:
    """A booked transaction, or None for pending or unreadable ones."""
    if raw.get("status", "BOOK") != "BOOK":
        return None
    try:
        amount = abs(Decimal(str(raw["transaction_amount"]["amount"])))
    except (KeyError, TypeError, InvalidOperation):
        return None
    when = _first(raw.get("booking_date"), raw.get("value_date"), raw.get("transaction_date"))
    if amount == 0 or not when:
        return None
    income = raw.get("credit_debit_indicator") == "CRDT"
    party = (raw.get("debtor") if income else raw.get("creditor")) or {}
    remittance = " ".join(raw.get("remittance_information") or []).strip()
    label = " ".join(str(_first(party.get("name"), remittance, raw.get("note"), "Opération bancaire")).split())[:255]
    account = (raw.get("debtor_account") if income else raw.get("creditor_account")) or {}
    iban = "".join(str(account.get("iban") or "").split()).upper()[:34] or None
    ref = _first(raw.get("transaction_id"), raw.get("entry_reference"))
    if not ref:
        # Some banks send no id: derive a stable one from the content.
        ref = "h:" + hashlib.sha256(f"{when}|{amount}|{income}|{label}|{remittance}".encode()).hexdigest()[:40]
    return Entry(ref=str(ref)[:255], type="income" if income else "expense", amount=amount,
                 date=date.fromisoformat(when[:10]), label=label,
                 communication=" ".join(remittance.split())[:1000] or None, counterparty_iban=iban)


def pick_balance(balances: list[dict]) -> Decimal | None:
    by_type = {item.get("balance_type"): item for item in balances}
    chosen = next((by_type[code] for code in BALANCE_ORDER if code in by_type), balances[0] if balances else None)
    if not chosen:
        return None
    try:
        return Decimal(str(chosen["balance_amount"]["amount"]))
    except (KeyError, TypeError, InvalidOperation):
        return None


def normalize_pattern(pattern: str) -> str:
    return " ".join(pattern.lower().split())[:100]


def rule_for(label: str, rules: list[tuple[str, object]]):
    """Category of the longest pattern found in the text (name, then communication, then IBAN).

    On a tie, the pattern found further along wins: a communication like "loyer"
    says more about the payment than the name of who received it.
    """
    text = " ".join(label.lower().split())
    hits = [(pattern, category) for pattern, category in rules if pattern and pattern in text]
    return max(hits, key=lambda hit: (len(hit[0]), text.rfind(hit[0])))[1] if hits else None


def account_name(raw: dict) -> str:
    return str(_first(raw.get("name"), raw.get("product"), raw.get("details"), "Compte bancaire"))[:255]


def account_iban(raw: dict) -> str | None:
    return (raw.get("account_id") or {}).get("iban")
