"""add company memberships and roles for phase 14

Revision ID: f3a8c1d6e902
Revises: e7a1b3c5d9f2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f3a8c1d6e902"
down_revision: Union[str, Sequence[str], None] = "e7a1b3c5d9f2"
branch_labels = None
depends_on = None


company_role = postgresql.ENUM(
    "OWNER",
    "ACCOUNTANT",
    "BILLING_OPERATOR",
    "VIEWER",
    name="company_role",
    create_type=False,
)
membership_status = postgresql.ENUM(
    "ACTIVE",
    "INVITED",
    "REVOKED",
    name="membership_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    company_role.create(bind, checkfirst=True)
    membership_status.create(bind, checkfirst=True)

    op.create_table(
        "company_memberships",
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
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("invited_email", sa.String(length=255), nullable=False),
        sa.Column("role", company_role, nullable=False),
        sa.Column("status", membership_status, nullable=False),
        sa.Column("invited_by", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id",
            "invited_email",
            name="uq_company_membership_company_email",
        ),
    )
    op.create_index(
        "ix_company_memberships_company_id",
        "company_memberships",
        ["company_id"],
        unique=False,
    )
    op.create_index(
        "ix_company_memberships_user_id",
        "company_memberships",
        ["user_id"],
        unique=False,
    )
    op.execute(
        """
        INSERT INTO company_memberships
            (id, created_at, updated_at, company_id, user_id, invited_email,
             role, status, invited_by)
        SELECT gen_random_uuid(), now(), now(), companies.id, users.id,
               lower(users.email), 'OWNER', 'ACTIVE', companies.owner_id
        FROM companies
        JOIN users ON users.id = companies.owner_id
        """
    )


def downgrade() -> None:
    op.drop_index(
        "ix_company_memberships_user_id", table_name="company_memberships"
    )
    op.drop_index(
        "ix_company_memberships_company_id", table_name="company_memberships"
    )
    op.drop_table("company_memberships")
    membership_status.drop(op.get_bind(), checkfirst=True)
    company_role.drop(op.get_bind(), checkfirst=True)
