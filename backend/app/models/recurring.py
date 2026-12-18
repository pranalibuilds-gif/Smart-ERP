import enum
import uuid
from datetime import date
from typing import Any

from sqlalchemy import Date, Enum, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin
from app.models.voucher import VoucherType


class RecurringFrequency(str, enum.Enum):
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    YEARLY = "YEARLY"


class RecurringStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"


class RecurringTemplate(TimestampMixin, Base):
    __tablename__ = "recurring_templates"
    __table_args__ = (
        UniqueConstraint(
            "company_id", "name", name="uq_recurring_template_company_name"
        ),
        Index(
            "ix_recurring_template_company_status_next_run",
            "company_id",
            "status",
            "next_run_date",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    voucher_type: Mapped[VoucherType] = mapped_column(
        Enum(VoucherType, name="voucher_type", native_enum=True),
        nullable=False,
    )
    frequency: Mapped[RecurringFrequency] = mapped_column(
        Enum(RecurringFrequency, name="recurring_frequency", native_enum=True),
        nullable=False,
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    next_run_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)
    last_run_date: Mapped[date | None] = mapped_column(Date)
    last_voucher_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vouchers.id", ondelete="SET NULL"),
    )
    status: Mapped[RecurringStatus] = mapped_column(
        Enum(RecurringStatus, name="recurring_status", native_enum=True),
        default=RecurringStatus.ACTIVE,
        nullable=False,
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
