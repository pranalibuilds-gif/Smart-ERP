"""add banking BRS phase 10

Revision ID: c5e7a9b2d4f1
Revises: a8d1e4b2c7f6
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c5e7a9b2d4f1"
down_revision: Union[str, Sequence[str], None] = "a8d1e4b2c7f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

status_enum = sa.Enum(
    "UNMATCHED",
    "MATCHED",
    "IGNORED",
    name="bank_statement_line_status",
)


def upgrade() -> None:
    op.create_table(
        "bank_statement_lines",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("bank_ledger_id", sa.UUID(), nullable=False),
        sa.Column("txn_date", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("reference_no", sa.String(length=255), nullable=True),
        sa.Column("withdrawal_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("deposit_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("running_balance", sa.Numeric(18, 4), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", status_enum, nullable=False),
        sa.Column("matched_voucher_entry_id", sa.UUID(), nullable=True),
        sa.Column("cleared_date", sa.Date(), nullable=True),
        sa.Column("imported_by", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["bank_ledger_id"], ["ledgers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["imported_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["matched_voucher_entry_id"], ["voucher_entries.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id",
            "bank_ledger_id",
            "fingerprint",
            name="uq_bank_statement_company_ledger_fingerprint",
        ),
        sa.UniqueConstraint(
            "matched_voucher_entry_id",
            name="uq_bank_statement_matched_voucher_entry",
        ),
    )
    op.create_index("ix_bank_statement_lines_company_id", "bank_statement_lines", ["company_id"])
    op.create_index("ix_bank_statement_lines_bank_ledger_id", "bank_statement_lines", ["bank_ledger_id"])


def downgrade() -> None:
    op.drop_index("ix_bank_statement_lines_bank_ledger_id", "bank_statement_lines")
    op.drop_index("ix_bank_statement_lines_company_id", "bank_statement_lines")
    op.drop_table("bank_statement_lines")
    status_enum.drop(op.get_bind(), checkfirst=True)
