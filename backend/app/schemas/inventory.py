from datetime import date
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


PositiveQuantity = Annotated[
    Decimal, Field(gt=0, max_digits=18, decimal_places=4)
]


class StockLayerResponse(BaseModel):
    id: UUID
    item_id: UUID
    warehouse_id: UUID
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
    warehouse_id: UUID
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
    warehouse_id: UUID | None = None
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


class WarehouseCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=255)]
    code: Annotated[
        str,
        Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$"),
    ]
    address: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value


class WarehouseUpdate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=255)] | None = None
    code: Annotated[
        str,
        Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$"),
    ] | None = None
    address: str | None = None
    is_default: bool | None = None
    is_active: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value


class WarehouseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    name: str
    code: str
    address: str | None
    is_default: bool
    is_active: bool


class StockTransferCreate(BaseModel):
    transfer_date: date
    item_id: UUID
    quantity: PositiveQuantity
    source_warehouse_id: UUID
    destination_warehouse_id: UUID
    narration: str | None = Field(default=None, max_length=1000)


class StockTransferResponse(BaseModel):
    voucher_id: UUID
    voucher_number: str
    voucher_date: date
    item_id: UUID
    source_warehouse_id: UUID
    destination_warehouse_id: UUID
    quantity: Decimal
    total_value: Decimal
