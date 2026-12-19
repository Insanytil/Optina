import uuid
from datetime import date as DateValue
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.transaction.schemas import Amount, Label, TransactionResponse


class TransferUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Amount
    date: DateValue
    label: Label
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("date")
    @classmethod
    def performed_date(cls, value: DateValue) -> DateValue:
        if value > DateValue.today():
            raise ValueError("La date ne peut pas être dans le futur.")
        return value


class TransferCreate(TransferUpdate):
    from_wallet_id: uuid.UUID
    to_wallet_id: uuid.UUID

    @model_validator(mode="after")
    def different_wallets(self):
        if self.from_wallet_id == self.to_wallet_id:
            raise ValueError("Choisissez deux portefeuilles différents.")
        return self


class TransferLink(BaseModel):
    """Turns an ordinary movement into a transfer leg.

    Either pair it with `counterpart_id` (an opposite movement of another wallet),
    or create the other leg in `wallet_id`."""
    model_config = ConfigDict(extra="forbid")
    transaction_id: uuid.UUID
    counterpart_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def one_target(self):
        if (self.counterpart_id is None) == (self.wallet_id is None):
            raise ValueError("Choisissez un mouvement correspondant ou un portefeuille.")
        return self


class TransferResponse(BaseModel):
    id: uuid.UUID
    amount: Decimal
    label: str
    note: str | None
    outgoing: TransactionResponse
    incoming: TransactionResponse
