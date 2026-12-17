import enum
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin


class StatementLineStatus(str, enum.Enum):
    UNMATCHED = "UNMATCHED"
    MATCHED = "MATCHED"
    IGNORED = "IGNORED"


class ChequeType(str, enum.Enum):
    ISSUED = "ISSUED"
    RECEIVED = "RECEIVED"


class ChequeStatus(str, enum.Enum):
    PENDING = "PENDING"
    DEPOSITED = "DEPOSITED"
    CLEARED = "CLEARED"
    BOUNCED = "BOUNCED"
    CANCELLED = "CANCELLED"


class BankStatementLine(TimestampMixin, Base):
    __tablename__ = "bank_statement_lines"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "bank_ledger_id",
            "fingerprint",
            name="uq_bank_statement_company_ledger_fingerprint",
        ),
        UniqueConstraint(
            "matched_voucher_entry_id",
            name="uq_bank_statement_matched_voucher_entry",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    bank_ledger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ledgers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reference_no: Mapped[str | None] = mapped_column(String(255))
    withdrawal_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )
    deposit_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )
    running_balance: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[StatementLineStatus] = mapped_column(
        Enum(
            StatementLineStatus,
            name="bank_statement_line_status",
            native_enum=True,
        ),
        default=StatementLineStatus.UNMATCHED,
        nullable=False,
    )
    matched_voucher_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("voucher_entries.id", ondelete="RESTRICT"),
    )
    cleared_date: Mapped[date | None] = mapped_column(Date)
    imported_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )


class ChequeRecord(TimestampMixin, Base):
    __tablename__ = "cheque_records"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_cheque_amount_positive"),
        UniqueConstraint(
            "company_id",
            "bank_ledger_id",
            "cheque_type",
            "cheque_number",
            name="uq_cheque_company_bank_type_number",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    bank_ledger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ledgers.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    party_ledger_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ledgers.id", ondelete="RESTRICT"),
    )
    voucher_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vouchers.id", ondelete="RESTRICT"),
    )
    cheque_number: Mapped[str] = mapped_column(String(64), nullable=False)
    cheque_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    cheque_type: Mapped[ChequeType] = mapped_column(
        Enum(ChequeType, name="cheque_type", native_enum=True),
        nullable=False,
    )
    status: Mapped[ChequeStatus] = mapped_column(
        Enum(ChequeStatus, name="cheque_status", native_enum=True),
        default=ChequeStatus.PENDING,
        nullable=False,
    )
    deposited_date: Mapped[date | None] = mapped_column(Date)
    cleared_date: Mapped[date | None] = mapped_column(Date)
    bounced_date: Mapped[date | None] = mapped_column(Date)
    bounce_reason: Mapped[str | None] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
