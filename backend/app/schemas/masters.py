from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models.accounting import AccountNature, BalanceType


Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
Money = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4)]
Quantity = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4)]


class AccountGroupCreate(BaseModel):
    name: Name
    nature: AccountNature
    parent_id: UUID | None = None


class AccountGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    name: str
    nature: AccountNature
    parent_id: UUID | None


class LedgerCreate(BaseModel):
    name: Name
    group_id: UUID
    opening_balance: Money = Decimal("0")
    opening_balance_type: BalanceType = BalanceType.DR
    gst_or_tax_id: str | None = None
    state_code: str | None = Field(default=None, min_length=2, max_length=2)
    mobile: str | None = None
    address: str | None = None


class LedgerUpdate(BaseModel):
    name: Name | None = None
    gst_or_tax_id: str | None = None
    state_code: str | None = Field(default=None, min_length=2, max_length=2)
    mobile: str | None = None
    address: str | None = None


class LedgerResponse(BaseModel):
    id: UUID
    company_id: UUID
    group_id: UUID
    group_name: str
    nature: AccountNature
    name: str
    opening_balance: Decimal
    opening_balance_type: BalanceType
    gst_or_tax_id: str | None
    state_code: str | None
    mobile: str | None
    address: str | None
    is_active: bool


class UnitCreate(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    symbol: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)
    ]


class UnitResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    name: str
    symbol: str


class StockGroupCreate(BaseModel):
    name: Name


class StockGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    name: str


class StockItemCreate(BaseModel):
    name: Name
    sku: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    hsn_code: str | None = None
    stock_group_id: UUID | None = None
    unit_id: UUID
    purchase_price: Money = Decimal("0")
    selling_price: Money = Decimal("0")
    tax_percent: Money = Decimal("0")
    reorder_level: Quantity = Decimal("0")
    opening_quantity: Quantity = Decimal("0")
    opening_rate: Money = Decimal("0")

    @model_validator(mode="after")
    def opening_stock_requires_rate(self) -> "StockItemCreate":
        if self.opening_quantity > 0 and self.opening_rate <= 0:
            raise ValueError("opening_rate must be greater than zero when opening_quantity is positive")
        return self


class StockItemUpdate(BaseModel):
    name: Name | None = None
    hsn_code: str | None = None
    stock_group_id: UUID | None = None
    unit_id: UUID | None = None
    purchase_price: Money | None = None
    selling_price: Money | None = None
    tax_percent: Money | None = None
    reorder_level: Quantity | None = None


class StockItemResponse(BaseModel):
    id: UUID
    company_id: UUID
    stock_group_id: UUID | None
    unit_id: UUID
    name: str
    sku: str
    hsn_code: str | None
    purchase_price: Decimal
    selling_price: Decimal
    tax_percent: Decimal
    reorder_level: Decimal
    is_active: bool
    current_stock: Decimal
