from datetime import date
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AuthorizationError, BusinessRuleError, NotFoundError
from app.models.accounting import AccountGroup, AccountNature, BalanceType, Ledger
from app.models.company import Company
from app.models.inventory import Warehouse
from app.models.membership import CompanyMembership, CompanyRole, MembershipStatus
from app.models.user import User
from app.schemas.company import CompanyCreate, CompanyUpdate
from app.services.gst_service import ensure_gst_ledgers


PRIMARY_GROUPS = [
    ("Assets", AccountNature.ASSET),
    ("Liabilities", AccountNature.LIABILITY),
    ("Income", AccountNature.INCOME),
    ("Expenses", AccountNature.EXPENSE),
]

SUB_GROUPS = [
    ("Sundry Debtors", AccountNature.ASSET, "Assets"),
    ("Sundry Creditors", AccountNature.LIABILITY, "Liabilities"),
    ("Bank Accounts", AccountNature.ASSET, "Assets"),
    ("Cash-in-Hand", AccountNature.ASSET, "Assets"),
    ("Sales Accounts", AccountNature.INCOME, "Income"),
    ("Purchase Accounts", AccountNature.EXPENSE, "Expenses"),
    ("Direct Expenses", AccountNature.EXPENSE, "Expenses"),
    ("Indirect Expenses", AccountNature.EXPENSE, "Expenses"),
    ("Duties & Taxes", AccountNature.LIABILITY, "Liabilities"),
]


def seed_default_coa(db: Session, company_id: UUID) -> None:
    primary_by_name: dict[str, AccountGroup] = {}
    for name, nature in PRIMARY_GROUPS:
        group = AccountGroup(company_id=company_id, name=name, nature=nature)
        db.add(group)
        db.flush()
        primary_by_name[name] = group

    cash_group: AccountGroup | None = None
    for name, nature, parent_name in SUB_GROUPS:
        group = AccountGroup(
            company_id=company_id,
            name=name,
            nature=nature,
            parent_id=primary_by_name[parent_name].id,
        )
        db.add(group)
        db.flush()
        if name == "Cash-in-Hand":
            cash_group = group

    if cash_group is None:
        raise RuntimeError("Cash-in-Hand group was not seeded")

    db.add(
        Ledger(
            company_id=company_id,
            group_id=cash_group.id,
            name="Cash",
            opening_balance=0,
            opening_balance_type=BalanceType.DR,
            is_active=True,
        )
    )


def create_company(db: Session, owner: User, payload: CompanyCreate) -> Company:
    owner_row = db.get(User, owner.id, with_for_update=True)
    if owner_row is None:
        raise NotFoundError("Owner not found")

    active_count = len(
        db.scalars(
            select(Company.id).where(
                Company.owner_id == owner.id,
                Company.is_active.is_(True),
            )
        ).all()
    )
    if active_count >= 5:
        raise BusinessRuleError("Maximum of 5 active companies allowed")

    company = Company(owner_id=owner.id, **payload.model_dump())
    db.add(company)
    db.flush()
    db.add(
        CompanyMembership(
            company_id=company.id,
            user_id=owner.id,
            invited_email=owner.email.lower(),
            role=CompanyRole.OWNER,
            status=MembershipStatus.ACTIVE,
            invited_by=owner.id,
        )
    )
    db.add(
        Warehouse(
            company_id=company.id,
            name="Main Warehouse",
            code="MAIN",
            is_default=True,
            is_active=True,
        )
    )
    db.flush()
    seed_default_coa(db, company.id)
    ensure_gst_ledgers(db, company.id)
    db.commit()
    db.refresh(company)
    return company


def list_companies(db: Session, owner: User) -> list[Company]:
    return list(
        db.scalars(
            select(Company)
            .outerjoin(
                CompanyMembership,
                CompanyMembership.company_id == Company.id,
            )
            .where(
                Company.is_active.is_(True),
                or_(
                    and_(
                        Company.owner_id == owner.id,
                        CompanyMembership.id.is_(None),
                    ),
                    and_(
                        CompanyMembership.user_id == owner.id,
                        CompanyMembership.status == MembershipStatus.ACTIVE,
                    ),
                ),
            )
            .distinct()
            .order_by(Company.created_at)
        )
    )


def get_owned_company(db: Session, owner: User, company_id: UUID) -> Company:
    company = db.scalar(
        select(Company)
        .outerjoin(
            CompanyMembership,
            CompanyMembership.company_id == Company.id,
        )
        .where(
            Company.id == company_id,
            Company.is_active.is_(True),
            or_(
                and_(
                    Company.owner_id == owner.id,
                    CompanyMembership.id.is_(None),
                ),
                and_(
                    CompanyMembership.user_id == owner.id,
                    CompanyMembership.role == CompanyRole.OWNER,
                    CompanyMembership.status == MembershipStatus.ACTIVE,
                ),
            ),
        )
        .distinct()
    )
    if company is None:
        raise NotFoundError("Company not found")
    return company


def update_company(
    db: Session, owner: User, company_id: UUID, payload: CompanyUpdate
) -> Company:
    company = get_owned_company(db, owner, company_id)
    changes = payload.model_dump(exclude_unset=True)
    fy_start = changes.get("fy_start", company.fy_start)
    fy_end = changes.get("fy_end", company.fy_end)
    if fy_start >= fy_end:
        raise BusinessRuleError("fy_start must be before fy_end")
    for field, value in changes.items():
        setattr(company, field, value)
    db.commit()
    db.refresh(company)
    return company


def soft_delete_company(db: Session, owner: User, company_id: UUID) -> None:
    company = get_owned_company(db, owner, company_id)
    company.is_active = False
    db.commit()
