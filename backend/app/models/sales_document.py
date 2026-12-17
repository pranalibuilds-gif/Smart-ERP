import enum
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Enum, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin
from app.models.voucher import SupplyType


class SalesDocumentType(str, enum.Enum):
    QUOTATION = "QUOTATION"
    ESTIMATE = "ESTIMATE"
    PROFORMA = "PROFORMA"


class SalesDocumentStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    SENT = "SENT"
    APPROVED = "APPROVED"
    CONVERTED = "CONVERTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class SalesDocument(TimestampMixin, Base):
    __tablename__ = "sales_documents"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "document_type", "document_number",
            name="uq_sales_document_company_type_number",
        ),
        UniqueConstraint(
            "converted_voucher_id",
            name="uq_sales_document_converted_voucher",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True, nullable=False,
    )
    document_type: Mapped[SalesDocumentType] = mapped_column(
        Enum(SalesDocumentType, name="sales_document_type", native_enum=True),
        nullable=False,
    )
    document_number: Mapped[str] = mapped_column(String(100), nullable=False)
    document_date: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date | None] = mapped_column(Date)
    party_ledger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ledgers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sales_ledger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ledgers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supply_type: Mapped[SupplyType] = mapped_column(
        Enum(SupplyType, name="supply_type", native_enum=True),
        nullable=False,
    )
    taxable_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    cgst_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    sgst_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    igst_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    gross_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    status: Mapped[SalesDocumentStatus] = mapped_column(
        Enum(SalesDocumentStatus, name="sales_document_status", native_enum=True),
        default=SalesDocumentStatus.DRAFT,
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(String(255))
    converted_voucher_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vouchers.id", ondelete="RESTRICT"),
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )


class SalesDocumentLine(TimestampMixin, Base):
    __tablename__ = "sales_document_lines"

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sales_documents.id", ondelete="CASCADE"),
        index=True, nullable=False,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stock_items.id", ondelete="RESTRICT"),
        nullable=False,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    cgst_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    sgst_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    igst_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
