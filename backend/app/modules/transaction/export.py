"""CSV export of movements, laid out for spreadsheets set up in French."""
import csv
import io
import re
import unicodedata
import uuid
from datetime import date as DateValue
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.wallet import Wallet
from app.models.wallet_transaction import TransactionKind, TransactionType, WalletTransaction
from app.modules.transaction.repository.transaction_repository import TransactionRepository
from app.modules.transaction.schemas import TransactionListParams

MAX_ROWS = 50_000
HEADER = ["Date", "Portefeuille", "Type", "Catégorie", "Libellé", "Montant", "Note", "Communication",
          "IBAN contrepartie", "Origine"]
# Spreadsheets run cells starting with these as formulas.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


class ExportTooLargeError(Exception):
    pass


def cell(value: str | None) -> str:
    text = value or ""
    return f"'{text}" if text.startswith(FORMULA_STARTS) else text


def amount(type: str, value: Decimal) -> str:
    signed = value if type == TransactionType.INCOME else -value
    return f"{signed:.2f}".replace(".", ",")


def kind_label(row: WalletTransaction) -> str:
    if row.kind == TransactionKind.OPENING_BALANCE:
        return "Solde initial"
    if row.kind == TransactionKind.TRANSFER:
        return "Virement entrant" if row.type == TransactionType.INCOME else "Virement sortant"
    return "Rentrée" if row.type == TransactionType.INCOME else "Dépense"


def category_paths(categories: list[Category]) -> dict[uuid.UUID, str]:
    by_id = {category.id: category for category in categories}
    paths: dict[uuid.UUID, str] = {}
    for category in categories:
        names, node, seen = [], category, set()
        while node is not None and node.id not in seen:
            seen.add(node.id)
            names.append(node.name)
            node = by_id.get(node.parent_id) if node.parent_id else None
        paths[category.id] = " › ".join(reversed(names))
    return paths


def filename(wallet_name: str | None, date_from: DateValue | None, date_to: DateValue | None) -> str:
    # Headers must stay ASCII: drop accents, then anything that is not a letter or digit.
    plain = unicodedata.normalize("NFKD", wallet_name or "tous").encode("ascii", "ignore").decode().lower()
    scope = re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "portefeuille"
    period = "-".join(value.isoformat() for value in (date_from, date_to) if value)
    return f"optina-{scope}{'-' + period if period else ''}.csv"


async def export_csv(db: AsyncSession, user_id: uuid.UUID, params: TransactionListParams) -> tuple[str, str]:
    """Returns (file name, CSV text with BOM) for every movement matching the filters."""
    clauses = TransactionRepository(db).filters(user_id=user_id, params=params)
    rows = list(await db.scalars(select(WalletTransaction).where(*clauses)
                                 .order_by(WalletTransaction.date, WalletTransaction.created_at, WalletTransaction.id)
                                 .limit(MAX_ROWS + 1)))
    if len(rows) > MAX_ROWS:
        raise ExportTooLargeError()
    wallets = dict((await db.execute(select(Wallet.id, Wallet.name).where(Wallet.user_id == user_id))).all())
    paths = category_paths(list(await db.scalars(select(Category).where(Category.user_id == user_id))))
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(HEADER)
    for row in rows:
        if row.kind == TransactionKind.TRANSFER:
            arrow = "←" if row.type == TransactionType.INCOME else "→"
            category = f"{arrow} {wallets.get(row.counterpart_wallet_id, '')}"
        else:
            category = paths.get(row.category_id, "") if row.category_id else ""
        origin = "Récurrence" if row.recurrence_id else "Banque" if row.bank_ref else "Saisie"
        writer.writerow([row.date.isoformat(), cell(wallets.get(row.wallet_id)), kind_label(row), cell(category),
                         cell(row.label), amount(row.type, row.amount), cell(row.note), cell(row.bank_communication),
                         cell(row.counterparty_iban), origin])
    name = filename(wallets.get(params.wallet_id) if params.wallet_id else None, params.date_from, params.date_to)
    return name, output.getvalue()
