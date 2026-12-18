"""add warehouses and stock transfers for phase 15

Revision ID: b7c9d2e4f601
Revises: f3a8c1d6e902
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7c9d2e4f601"
down_revision: Union[str, Sequence[str], None] = "f3a8c1d6e902"
branch_labels = None
depends_on = None


VOUCHER_TYPES_BEFORE_TRANSFER = (
    "'SALES', 'PURCHASE', 'PAYMENT', 'RECEIPT', 'CONTRA', "
    "'JOURNAL', 'CREDIT_NOTE', 'DEBIT_NOTE'"
)


def upgrade() -> None:
    op.execute("ALTER TYPE voucher_type ADD VALUE IF NOT EXISTS 'STOCK_TRANSFER'")
    op.create_table(
        "warehouses",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("company_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column(
            "is_default",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id", "code", name="uq_warehouse_company_code"
        ),
        sa.UniqueConstraint(
            "company_id", "name", name="uq_warehouse_company_name"
        ),
    )
    op.create_index(
        "ix_warehouses_company_id", "warehouses", ["company_id"], unique=False
    )
    op.create_index(
        "uq_warehouse_company_default",
        "warehouses",
        ["company_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.execute(
        """
        INSERT INTO warehouses
            (id, created_at, updated_at, company_id, name, code, is_default, is_active)
        SELECT gen_random_uuid(), now(), now(), companies.id,
               'Main Warehouse', 'MAIN', true, true
        FROM companies
        """
    )

    op.add_column(
        "stock_layers",
        sa.Column("warehouse_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "inventory_transactions",
        sa.Column("warehouse_id", sa.UUID(), nullable=True),
    )
    op.add_column(
        "voucher_item_lines",
        sa.Column("warehouse_id", sa.UUID(), nullable=True),
    )
    op.execute(
        """
        UPDATE stock_layers AS stock
        SET warehouse_id = warehouse.id
        FROM warehouses AS warehouse
        WHERE warehouse.company_id = stock.company_id
          AND warehouse.is_default
        """
    )
    op.execute(
        """
        UPDATE inventory_transactions AS movement
        SET warehouse_id = warehouse.id
        FROM warehouses AS warehouse
        WHERE warehouse.company_id = movement.company_id
          AND warehouse.is_default
        """
    )
    op.execute(
        """
        UPDATE voucher_item_lines AS line
        SET warehouse_id = warehouse.id
        FROM vouchers AS voucher, warehouses AS warehouse
        WHERE line.voucher_id = voucher.id
          AND warehouse.company_id = voucher.company_id
          AND warehouse.is_default
        """
    )
    op.alter_column("stock_layers", "warehouse_id", nullable=False)
    op.alter_column(
        "inventory_transactions", "warehouse_id", nullable=False
    )
    op.alter_column("voucher_item_lines", "warehouse_id", nullable=False)
    op.create_foreign_key(
        None,
        "stock_layers",
        "warehouses",
        ["warehouse_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        None,
        "inventory_transactions",
        "warehouses",
        ["warehouse_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        None,
        "voucher_item_lines",
        "warehouses",
        ["warehouse_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_stock_layers_warehouse_id",
        "stock_layers",
        ["warehouse_id"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_transactions_warehouse_id",
        "inventory_transactions",
        ["warehouse_id"],
        unique=False,
    )
    op.create_index(
        "ix_voucher_item_lines_warehouse_id",
        "voucher_item_lines",
        ["warehouse_id"],
        unique=False,
    )
    op.drop_index(
        "ix_stock_layer_company_item_remaining", table_name="stock_layers"
    )
    op.create_index(
        "ix_stock_layer_company_item_warehouse_remaining",
        "stock_layers",
        ["company_id", "item_id", "warehouse_id", "remaining_qty"],
        unique=False,
    )


def downgrade() -> None:
    has_transfers = op.get_bind().execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM vouchers "
            "WHERE voucher_type::text = 'STOCK_TRANSFER')"
        )
    ).scalar_one()
    if has_transfers:
        raise RuntimeError(
            "Cannot downgrade warehouse support while STOCK_TRANSFER vouchers exist"
        )

    op.drop_index(
        "ix_stock_layer_company_item_warehouse_remaining",
        table_name="stock_layers",
    )
    op.create_index(
        "ix_stock_layer_company_item_remaining",
        "stock_layers",
        ["company_id", "item_id", "remaining_qty"],
        unique=False,
    )
    op.drop_index(
        "ix_voucher_item_lines_warehouse_id",
        table_name="voucher_item_lines",
    )
    op.drop_index(
        "ix_inventory_transactions_warehouse_id",
        table_name="inventory_transactions",
    )
    op.drop_index("ix_stock_layers_warehouse_id", table_name="stock_layers")
    op.drop_constraint(
        "voucher_item_lines_warehouse_id_fkey",
        "voucher_item_lines",
        type_="foreignkey",
    )
    op.drop_constraint(
        "inventory_transactions_warehouse_id_fkey",
        "inventory_transactions",
        type_="foreignkey",
    )
    op.drop_constraint(
        "stock_layers_warehouse_id_fkey",
        "stock_layers",
        type_="foreignkey",
    )
    op.drop_column("voucher_item_lines", "warehouse_id")
    op.drop_column("inventory_transactions", "warehouse_id")
    op.drop_column("stock_layers", "warehouse_id")
    op.drop_index("uq_warehouse_company_default", table_name="warehouses")
    op.drop_index("ix_warehouses_company_id", table_name="warehouses")
    op.drop_table("warehouses")

    op.execute("CREATE TYPE voucher_type_v15 AS ENUM (" + VOUCHER_TYPES_BEFORE_TRANSFER + ")")
    op.execute(
        "ALTER TABLE vouchers ALTER COLUMN voucher_type TYPE voucher_type_v15 "
        "USING voucher_type::text::voucher_type_v15"
    )
    op.execute("DROP TYPE voucher_type")
    op.execute("ALTER TYPE voucher_type_v15 RENAME TO voucher_type")
