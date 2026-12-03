from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


PositiveQuantity = Annotated[
    Decimal, Field(gt=0, max_digits=18, decimal_places=4)
]


class StockLayerResponse(BaseModel):
    id: UUID
    item_id: UUID
    item_name: str
    sku: str
    source_voucher_id: UUID | None
    received_date: date
    initial_qty: Decimal
    remaining_qty: Decimal
    unit_cost: Decimal
    remaining_value: Decimal


class InventoryMovementResponse(BaseModel):
    id: UUID
    voucher_id: UUID
    voucher_number: str
    voucher_date: date
    item_id: UUID
    item_name: str
    direction: str
    quantity: Decimal
    rate: Decimal
    total_value: Decimal


class InventoryValuationResponse(BaseModel):
    item_id: UUID
    item_name: str
    sku: str
    quantity: Decimal
    valuation: Decimal


class StockAdjustmentCreate(BaseModel):
    voucher_number: Annotated[str, Field(min_length=1, max_length=100)]
    voucher_date: date
    item_id: UUID
    quantity: PositiveQuantity
    expense_ledger_id: UUID
    inventory_ledger_id: UUID
    narration: str | None = None

    @model_validator(mode="after")
    def ledgers_must_differ(self) -> "StockAdjustmentCreate":
        if self.expense_ledger_id == self.inventory_ledger_id:
            raise ValueError("Expense and inventory ledgers must be different")
        return self


class StockAdjustmentResponse(BaseModel):
    voucher_id: UUID
    voucher_number: str
    inventory_transaction_id: UUID
    quantity: Decimal
    total_value: Decimal
