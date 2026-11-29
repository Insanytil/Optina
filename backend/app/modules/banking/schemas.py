import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.transaction.schemas import TransactionResponse


class Aspsp(BaseModel):
    name: str
    country: str
    logo: str | None = None


class StartConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    aspsp_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] = "BE"


class CompleteConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    state: Annotated[str, StringConstraints(min_length=1, max_length=64)]


class RedirectResponse(BaseModel):
    url: str


class BankAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    iban: str | None
    currency: str
    wallet_id: uuid.UUID | None
    import_from: date | None
    bank_balance: Decimal | None
    balance_at: datetime | None
    last_synced_at: datetime | None
    # Bank balance minus the wallet's balance; None when unknown or unlinked.
    gap: Decimal | None = None


class BankConnectionResponse(BaseModel):
    id: uuid.UUID
    aspsp_name: str
    aspsp_country: str
    status: str
    valid_until: datetime | None
    accounts: list[BankAccountResponse]


class LinkAccount(BaseModel):
    """Link to an existing wallet, or create one named `new_wallet_name`."""

    model_config = ConfigDict(extra="forbid")
    wallet_id: uuid.UUID | None = None
    new_wallet_name: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] = None
    import_from: date | None = None

    @model_validator(mode="after")
    def one_target(self):
        if (self.wallet_id is None) == (self.new_wallet_name is None):
            raise ValueError("Choisissez un portefeuille existant ou donnez un nom au nouveau.")
        return self


class SyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    force: bool = False
    account_id: uuid.UUID | None = None


class SyncResult(BaseModel):
    accounts: int = 0
    imported: int = 0
    matched: int = 0
    to_review: int = 0
    # Accounts left alone because they were read moments ago.
    recent: int = 0
    errors: list[str] = Field(default_factory=list)


class InboxItem(BaseModel):
    transaction: TransactionResponse
    # Look-alike entries when the import may be a duplicate.
    candidates: list[TransactionResponse] = Field(default_factory=list)


class MergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    into: uuid.UUID


class RuleWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pattern: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    category_id: uuid.UUID


class RuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    pattern: str
    category_id: uuid.UUID
    applied: int = 0
