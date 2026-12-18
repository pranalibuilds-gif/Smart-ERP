import enum
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin


class VoucherType(str, enum.Enum):
    SALES = "SALES"
    PURCHASE = "PURCHASE"
    PAYMENT = "PAYMENT"
    RECEIPT = "RECEIPT"
    CONTRA = "CONTRA"
    JOURNAL = "JOURNAL"
    CREDIT_NOTE = "CREDIT_NOTE"
    DEBIT_NOTE = "DEBIT_NOTE"
    STOCK_TRANSFER = "STOCK_TRANSFER"


class SupplyType(str, enum.Enum):
    INTRA_STATE = "INTRA_STATE"
    INTER_STATE = "INTER_STATE"
    NONE = "NONE"


class Voucher(TimestampMixin, Base):
    __tablename__ = "vouchers"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "voucher_type", "voucher_number",
            name="uq_voucher_company_type_number",
        ),
        CheckConstraint("total_amount >= 0", name="ck_voucher_total_amount"),
        Index("ix_voucher_company_date", "company_id", "voucher_date"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    voucher_type: Mapped[VoucherType] = mapped_column(
        Enum(VoucherType, name="voucher_type", native_enum=True),
        nullable=False,
    )
    voucher_number: Mapped[str] = mapped_column(String(100), nullable=False)
    voucher_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    party_ledger_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ledgers.id", ondelete="RESTRICT"),
    )
    narration: Mapped[str | None] = mapped_column(Text)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    is_reversed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reversed_by_voucher_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vouchers.id", ondelete="RESTRICT"),
    )
    original_voucher_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vouchers.id", ondelete="RESTRICT"),
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )


class VoucherEntry(TimestampMixin, Base):
    __tablename__ = "voucher_entries"
    __table_args__ = (
        CheckConstraint("debit_amount >= 0", name="ck_voucher_entry_debit"),
        CheckConstraint("credit_amount >= 0", name="ck_voucher_entry_credit"),
        Index("ix_voucher_entry_company_ledger", "voucher_id", "ledger_id"),
    )

    voucher_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vouchers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    ledger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ledgers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    debit_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )
    credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )


class VoucherItemLine(TimestampMixin, Base):
    __tablename__ = "voucher_item_lines"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="ck_voucher_item_quantity"),
        CheckConstraint("rate >= 0", name="ck_voucher_item_rate"),
        CheckConstraint("tax_percent >= 0", name="ck_voucher_item_tax_percent"),
        CheckConstraint("tax_amount >= 0", name="ck_voucher_item_tax_amount"),
        CheckConstraint("line_total >= 0", name="ck_voucher_item_line_total"),
    )

    voucher_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vouchers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    original_item_line_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "voucher_item_lines.id",
            ondelete="RESTRICT",
            name="fk_voucher_item_line_original_item_line",
        ),
        index=True,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stock_items.id", ondelete="RESTRICT"),
        nullable=False,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    taxable_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    supply_type: Mapped[SupplyType | None] = mapped_column(
        Enum(SupplyType, name="supply_type", native_enum=True)
    )
    cgst_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    cgst_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    sgst_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    sgst_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    igst_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    igst_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
