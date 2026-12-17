from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SalesDocumentLineInput(BaseModel):
    item_id: UUID
    quantity: Decimal = Field(gt=0)
    rate: Decimal = Field(ge=0)
    tax_percent: Decimal | None = None


class SalesDocumentCreate(BaseModel):
    document_type: Literal["QUOTATION", "ESTIMATE", "PROFORMA"]
    document_date: date
    valid_until: date | None = None
    party_ledger_id: UUID
    sales_ledger_id: UUID
    notes: str | None = None
    items: list[SalesDocumentLineInput] = Field(min_length=1)


class SalesDocumentUpdate(BaseModel):
    document_date: date | None = None
    valid_until: date | None = None
    party_ledger_id: UUID | None = None
    sales_ledger_id: UUID | None = None
    notes: str | None = None
    items: list[SalesDocumentLineInput] | None = Field(default=None, min_length=1)


class StatusUpdate(BaseModel):
    status: str


class ConversionRequest(BaseModel):
    voucher_date: date | None = None
