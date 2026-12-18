import enum
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin


class StockDirection(str, enum.Enum):
    IN = "IN"
    OUT = "OUT"


class Warehouse(TimestampMixin, Base):
    __tablename__ = "warehouses"
    __table_args__ = (
        UniqueConstraint("company_id", "code", name="uq_warehouse_company_code"),
        UniqueConstraint("company_id", "name", name="uq_warehouse_company_name"),
        Index(
            "uq_warehouse_company_default",
            "company_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )


class Unit(TimestampMixin, Base):
    __tablename__ = "units"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_unit_company_name"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)


class StockGroup(TimestampMixin, Base):
    __tablename__ = "stock_groups"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_stock_group_company_name"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)


class StockItem(TimestampMixin, Base):
    __tablename__ = "stock_items"
    __table_args__ = (
        UniqueConstraint("company_id", "sku", name="uq_stock_item_company_sku"),
        CheckConstraint("purchase_price >= 0", name="ck_stock_item_purchase_price"),
        CheckConstraint("selling_price >= 0", name="ck_stock_item_selling_price"),
        CheckConstraint("tax_percent >= 0", name="ck_stock_item_tax_percent"),
        CheckConstraint("reorder_level >= 0", name="ck_stock_item_reorder_level"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True, nullable=False
    )
    stock_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_groups.id", ondelete="RESTRICT")
    )
    unit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("units.id", ondelete="RESTRICT"),
        nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sku: Mapped[str] = mapped_column(String(100), nullable=False)
    hsn_code: Mapped[str | None] = mapped_column(String(100))
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0"), nullable=False)
    selling_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0"), nullable=False)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0"), nullable=False)
    reorder_level: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=Decimal("0"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class StockLayer(TimestampMixin, Base):
    __tablename__ = "stock_layers"
    __table_args__ = (
        CheckConstraint("initial_qty >= 0", name="ck_stock_layer_initial_qty"),
        CheckConstraint("remaining_qty >= 0", name="ck_stock_layer_remaining_qty"),
        CheckConstraint("unit_cost >= 0", name="ck_stock_layer_unit_cost"),
        Index(
            "ix_stock_layer_company_item_warehouse_remaining",
            "company_id",
            "item_id",
            "warehouse_id",
            "remaining_qty",
        ),
        UniqueConstraint(
            "source_inventory_transaction_id",
            name="uq_stock_layer_source_inventory_transaction",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True, nullable=False
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_items.id", ondelete="RESTRICT"),
        index=True, nullable=False
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    source_voucher_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vouchers.id", ondelete="RESTRICT")
    )
    source_inventory_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "inventory_transactions.id",
            ondelete="RESTRICT",
            name="fk_stock_layer_source_inventory_transaction",
        ),
    )
    received_date: Mapped[date] = mapped_column(nullable=False)
    initial_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    remaining_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)


class InventoryTransaction(TimestampMixin, Base):
    __tablename__ = "inventory_transactions"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="ck_inventory_quantity"),
        CheckConstraint("rate >= 0", name="ck_inventory_rate"),
        CheckConstraint("total_value >= 0", name="ck_inventory_total_value"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True, nullable=False
    )
    reverses_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "inventory_transactions.id",
            ondelete="RESTRICT",
            name="fk_inventory_transaction_reverses_transaction",
        ),
        index=True,
    )
    voucher_item_line_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "voucher_item_lines.id",
            ondelete="RESTRICT",
            name="fk_inventory_transaction_voucher_item_line",
        ),
        index=True,
    )
    voucher_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vouchers.id", ondelete="RESTRICT"),
        nullable=False
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_items.id", ondelete="RESTRICT"),
        nullable=False
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    direction: Mapped[StockDirection] = mapped_column(
        Enum(StockDirection, name="stock_direction", native_enum=True),
        nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    total_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)


class FifoConsumption(TimestampMixin, Base):
    __tablename__ = "fifo_consumptions"
    __table_args__ = (
        CheckConstraint("quantity_consumed >= 0", name="ck_fifo_quantity_consumed"),
        CheckConstraint("unit_cost >= 0", name="ck_fifo_unit_cost"),
    )

    inventory_transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inventory_transactions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    stock_layer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stock_layers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    quantity_consumed: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)


class FifoRestoration(TimestampMixin, Base):
    __tablename__ = "fifo_restorations"
    __table_args__ = (
        CheckConstraint("quantity_restored > 0", name="ck_fifo_restoration_quantity"),
        CheckConstraint("unit_cost >= 0", name="ck_fifo_restoration_unit_cost"),
        UniqueConstraint(
            "restoration_transaction_id",
            "original_consumption_id",
            name="uq_fifo_restoration_transaction_consumption",
        ),
    )

    restoration_transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inventory_transactions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    original_consumption_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("fifo_consumptions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity_restored: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
