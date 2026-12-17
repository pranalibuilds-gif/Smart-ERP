import enum
import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Boolean,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin


class AccountNature(str, enum.Enum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    INCOME = "INCOME"
    EXPENSE = "EXPENSE"


class BalanceType(str, enum.Enum):
    DR = "DR"
    CR = "CR"


class AccountGroup(TimestampMixin, Base):
    __tablename__ = "account_groups"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_account_group_company_name"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    nature: Mapped[AccountNature] = mapped_column(
        Enum(AccountNature, name="account_nature", native_enum=True),
        nullable=False,
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("account_groups.id", ondelete="RESTRICT"),
    )


class Ledger(TimestampMixin, Base):
    __tablename__ = "ledgers"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_ledger_company_name"),
        CheckConstraint("opening_balance >= 0", name="ck_ledger_opening_balance_nonnegative"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("account_groups.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    opening_balance: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )
    opening_balance_type: Mapped[BalanceType] = mapped_column(
        Enum(BalanceType, name="balance_type", native_enum=True),
        default=BalanceType.DR,
        nullable=False,
    )
    gst_or_tax_id: Mapped[str | None] = mapped_column(String(100))
    state_code: Mapped[str | None] = mapped_column(String(2))
    mobile: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
