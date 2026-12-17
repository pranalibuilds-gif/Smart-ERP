"""add GST phase 8 fields

Revision ID: a8d1e4b2c7f6
Revises: bdc172079b4b
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a8d1e4b2c7f6"
down_revision: Union[str, Sequence[str], None] = "bdc172079b4b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

supply_type = sa.Enum("INTRA_STATE", "INTER_STATE", "NONE", name="supply_type")


def upgrade() -> None:
    op.add_column("companies", sa.Column("state_code", sa.String(length=2), nullable=True))
    op.add_column("ledgers", sa.Column("state_code", sa.String(length=2), nullable=True))
    supply_type.create(op.get_bind(), checkfirst=True)
    op.add_column("voucher_item_lines", sa.Column("taxable_amount", sa.Numeric(18, 4), nullable=True))
    op.add_column("voucher_item_lines", sa.Column("supply_type", supply_type, nullable=True))
    op.add_column("voucher_item_lines", sa.Column("cgst_rate", sa.Numeric(18, 4), nullable=True))
    op.add_column("voucher_item_lines", sa.Column("cgst_amount", sa.Numeric(18, 4), nullable=True))
    op.add_column("voucher_item_lines", sa.Column("sgst_rate", sa.Numeric(18, 4), nullable=True))
    op.add_column("voucher_item_lines", sa.Column("sgst_amount", sa.Numeric(18, 4), nullable=True))
    op.add_column("voucher_item_lines", sa.Column("igst_rate", sa.Numeric(18, 4), nullable=True))
    op.add_column("voucher_item_lines", sa.Column("igst_amount", sa.Numeric(18, 4), nullable=True))


def downgrade() -> None:
    op.drop_column("voucher_item_lines", "igst_amount")
    op.drop_column("voucher_item_lines", "igst_rate")
    op.drop_column("voucher_item_lines", "sgst_amount")
    op.drop_column("voucher_item_lines", "sgst_rate")
    op.drop_column("voucher_item_lines", "cgst_amount")
    op.drop_column("voucher_item_lines", "cgst_rate")
    op.drop_column("voucher_item_lines", "supply_type")
    op.drop_column("voucher_item_lines", "taxable_amount")
    supply_type.drop(op.get_bind(), checkfirst=True)
    op.drop_column("ledgers", "state_code")
    op.drop_column("companies", "state_code")
