"""add recurring voucher templates for phase 16

Revision ID: c2f6a8d1e4b7
Revises: b7c9d2e4f601
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c2f6a8d1e4b7"
down_revision: Union[str, Sequence[str], None] = "b7c9d2e4f601"
branch_labels = None
depends_on = None


recurring_frequency = postgresql.ENUM(
    "WEEKLY",
    "MONTHLY",
    "QUARTERLY",
    "YEARLY",
    name="recurring_frequency",
    create_type=False,
)
recurring_status = postgresql.ENUM(
    "ACTIVE",
    "PAUSED",
    "COMPLETED",
    name="recurring_status",
    create_type=False,
)
voucher_type = postgresql.ENUM(name="voucher_type", create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    recurring_frequency.create(bind, checkfirst=True)
    recurring_status.create(bind, checkfirst=True)

    op.create_table(
        "recurring_templates",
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
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("voucher_type", voucher_type, nullable=False),
        sa.Column("frequency", recurring_frequency, nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("next_run_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("last_run_date", sa.Date(), nullable=True),
        sa.Column("last_voucher_id", sa.UUID(), nullable=True),
        sa.Column("status", recurring_status, nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["last_voucher_id"], ["vouchers.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id", "name", name="uq_recurring_template_company_name"
        ),
    )
    op.create_index(
        "ix_recurring_template_company_status_next_run",
        "recurring_templates",
        ["company_id", "status", "next_run_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_recurring_template_company_status_next_run",
        table_name="recurring_templates",
    )
    op.drop_table("recurring_templates")
    recurring_status.drop(op.get_bind(), checkfirst=True)
    recurring_frequency.drop(op.get_bind(), checkfirst=True)
