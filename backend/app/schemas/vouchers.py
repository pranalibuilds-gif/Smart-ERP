from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models.voucher import VoucherType


PositiveQuantity = Annotated[
    Decimal, Field(gt=0, max_digits=18, decimal_places=4)
]
NonNegativeMoney = Annotated[
    Decimal, Field(ge=0, max_digits=18, decimal_places=4)
]
VoucherNumber = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class VoucherItemInput(BaseModel):
    item_id: UUID
    warehouse_id: UUID | None = None
    quantity: PositiveQuantity
    rate: NonNegativeMoney
    tax_percent: NonNegativeMoney | None = None


class ItemVoucherCreate(BaseModel):
    voucher_date: date
    party_ledger_id: UUID
    account_ledger_id: UUID
    tax_ledger_id: UUID | None = None
    narration: str | None = None
    items: Annotated[list[VoucherItemInput], Field(min_length=1)]


class NoteItemInput(BaseModel):
    item_id: UUID
    quantity: PositiveQuantity


class NoteVoucherCreate(BaseModel):
    original_voucher_id: UUID
    voucher_date: date
    tax_ledger_id: UUID | None = None
    narration: str | None = None
    items: Annotated[list[NoteItemInput], Field(min_length=1)]


class VoucherEntryInput(BaseModel):
    ledger_id: UUID
    debit_amount: NonNegativeMoney = Decimal("0")
    credit_amount: NonNegativeMoney = Decimal("0")

    @model_validator(mode="after")
    def exactly_one_side(self) -> "VoucherEntryInput":
        if (self.debit_amount > 0) == (self.credit_amount > 0):
            raise ValueError("Each entry must have a positive debit or credit, but not both")
        return self


class AccountingVoucherCreate(BaseModel):
    voucher_type: VoucherType
    voucher_date: date
    narration: str | None = None
    entries: Annotated[list[VoucherEntryInput], Field(min_length=2)]

    @model_validator(mode="after")
    def allowed_type(self) -> "AccountingVoucherCreate":
        if self.voucher_type not in {
            VoucherType.PAYMENT,
            VoucherType.RECEIPT,
            VoucherType.CONTRA,
            VoucherType.JOURNAL,
        }:
            raise ValueError("Accounting endpoint accepts PAYMENT, RECEIPT, CONTRA, or JOURNAL")
        return self


class VoucherReverseRequest(BaseModel):
    reversal_date: date | None = None
    reason: str | None = Field(default=None, max_length=1000)


class VoucherEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ledger_id: UUID
    debit_amount: Decimal
    credit_amount: Decimal


class VoucherItemLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_id: UUID
    warehouse_id: UUID
    original_item_line_id: UUID | None
    quantity: Decimal
    rate: Decimal
    tax_percent: Decimal
    tax_amount: Decimal
    line_total: Decimal
    taxable_amount: Decimal | None = None
    supply_type: str | None = None
    cgst_rate: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_rate: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_rate: Decimal | None = None
    igst_amount: Decimal | None = None


class VoucherListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    voucher_type: VoucherType
    voucher_number: str
    voucher_date: date
    party_ledger_id: UUID | None
    narration: str | None
    total_amount: Decimal
    is_reversed: bool
    reversed_by_voucher_id: UUID | None
    original_voucher_id: UUID | None


class VoucherResponse(VoucherListResponse):
    created_by: UUID
    entries: list[VoucherEntryResponse]
    items: list[VoucherItemLineResponse]
