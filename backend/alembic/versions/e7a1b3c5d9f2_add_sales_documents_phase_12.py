"""add pre-billing sales documents phase 12

Revision ID: e7a1b3c5d9f2
Revises: d6f8a0c3e5b2
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e7a1b3c5d9f2"
down_revision: Union[str, Sequence[str], None] = "d6f8a0c3e5b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DO $$ BEGIN CREATE TYPE sales_document_type AS ENUM ('QUOTATION', 'ESTIMATE', 'PROFORMA'); EXCEPTION WHEN duplicate_object THEN NULL; END $$")
    op.execute("DO $$ BEGIN CREATE TYPE sales_document_status AS ENUM ('DRAFT', 'SENT', 'APPROVED', 'CONVERTED', 'EXPIRED', 'CANCELLED'); EXCEPTION WHEN duplicate_object THEN NULL; END $$")
    doc_type = postgresql.ENUM("QUOTATION", "ESTIMATE", "PROFORMA", name="sales_document_type", create_type=False)
    doc_status = postgresql.ENUM("DRAFT", "SENT", "APPROVED", "CONVERTED", "EXPIRED", "CANCELLED", name="sales_document_status", create_type=False)
    supply = postgresql.ENUM("INTRA_STATE", "INTER_STATE", "NONE", name="supply_type", create_type=False)
    op.create_table(
        "sales_documents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("document_type", doc_type, nullable=False),
        sa.Column("document_number", sa.String(100), nullable=False),
        sa.Column("document_date", sa.Date(), nullable=False),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("party_ledger_id", sa.UUID(), nullable=False),
        sa.Column("sales_ledger_id", sa.UUID(), nullable=False),
        sa.Column("supply_type", supply, nullable=False),
        sa.Column("taxable_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("cgst_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("sgst_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("igst_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("tax_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("gross_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("status", doc_status, nullable=False),
        sa.Column("notes", sa.String(255), nullable=True),
        sa.Column("converted_voucher_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["party_ledger_id"], ["ledgers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sales_ledger_id"], ["ledgers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["converted_voucher_id"], ["vouchers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "document_type", "document_number", name="uq_sales_document_company_type_number"),
        sa.UniqueConstraint("converted_voucher_id", name="uq_sales_document_converted_voucher"),
    )
    op.create_table(
        "sales_document_lines",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("item_id", sa.UUID(), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("rate", sa.Numeric(18, 4), nullable=False),
        sa.Column("tax_percent", sa.Numeric(18, 4), nullable=False),
        sa.Column("taxable_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("cgst_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("sgst_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("igst_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("tax_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("line_total", sa.Numeric(18, 4), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["sales_documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["item_id"], ["stock_items.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sales_documents_company_id", "sales_documents", ["company_id"])
    op.create_index("ix_sales_document_lines_document_id", "sales_document_lines", ["document_id"])


def downgrade() -> None:
    op.drop_table("sales_document_lines")
    op.drop_table("sales_documents")
    op.execute("DROP TYPE IF EXISTS sales_document_status")
    op.execute("DROP TYPE IF EXISTS sales_document_type")
