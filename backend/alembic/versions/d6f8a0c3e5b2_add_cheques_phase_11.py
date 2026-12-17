"""add cheque PDC phase 11

Revision ID: d6f8a0c3e5b2
Revises: c5e7a9b2d4f1
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d6f8a0c3e5b2"
down_revision: Union[str, Sequence[str], None] = "c5e7a9b2d4f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    cheque_type = postgresql.ENUM(
        "ISSUED", "RECEIVED", name="cheque_type", create_type=False,
    )
    cheque_status = postgresql.ENUM(
        "PENDING", "DEPOSITED", "CLEARED", "BOUNCED", "CANCELLED",
        name="cheque_status",
        create_type=False,
    )
    cheque_type.create(op.get_bind(), checkfirst=True)
    cheque_status.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "cheque_records",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("bank_ledger_id", sa.UUID(), nullable=False),
        sa.Column("party_ledger_id", sa.UUID(), nullable=True),
        sa.Column("voucher_id", sa.UUID(), nullable=True),
        sa.Column("cheque_number", sa.String(length=64), nullable=False),
        sa.Column("cheque_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("cheque_type", cheque_type, nullable=False),
        sa.Column("status", cheque_status, nullable=False),
        sa.Column("deposited_date", sa.Date(), nullable=True),
        sa.Column("cleared_date", sa.Date(), nullable=True),
        sa.Column("bounced_date", sa.Date(), nullable=True),
        sa.Column("bounce_reason", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_cheque_amount_positive"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["bank_ledger_id"], ["ledgers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["party_ledger_id"], ["ledgers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["voucher_id"], ["vouchers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id", "bank_ledger_id", "cheque_type", "cheque_number",
            name="uq_cheque_company_bank_type_number",
        ),
    )
    op.create_index("ix_cheque_records_company_id", "cheque_records", ["company_id"])
    op.create_index("ix_cheque_records_bank_ledger_id", "cheque_records", ["bank_ledger_id"])


def downgrade() -> None:
    op.drop_index("ix_cheque_records_bank_ledger_id", "cheque_records")
    op.drop_index("ix_cheque_records_company_id", "cheque_records")
    op.drop_table("cheque_records")
    postgresql.ENUM(name="cheque_status").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="cheque_type").drop(op.get_bind(), checkfirst=True)
