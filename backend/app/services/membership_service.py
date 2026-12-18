from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AuthorizationError,
    BusinessRuleError,
    ConflictError,
    NotFoundError,
)
from app.models.audit import AuditLog
from app.models.company import Company
from app.models.membership import (
    CompanyMembership,
    CompanyRole,
    MembershipStatus,
)
from app.models.user import User
from app.schemas.members import MembershipInvite


def list_memberships(db: Session, company_id: UUID) -> list[CompanyMembership]:
    return list(
        db.scalars(
            select(CompanyMembership)
            .where(
                CompanyMembership.company_id == company_id,
                CompanyMembership.status.in_(
                    [MembershipStatus.ACTIVE, MembershipStatus.INVITED]
                ),
            )
            .order_by(CompanyMembership.created_at, CompanyMembership.id)
        )
    )


def invite_member(
    db: Session,
    company: Company,
    actor: User,
    payload: MembershipInvite,
) -> CompanyMembership:
    _lock_company(db, company.id)
    email = str(payload.email).lower()
    existing_user = db.scalar(
        select(User).where(func.lower(User.email) == email)
    )
    if existing_user is not None and not existing_user.is_active:
        raise BusinessRuleError("Cannot invite an inactive user")

    membership = db.scalar(
        select(CompanyMembership)
        .where(
            CompanyMembership.company_id == company.id,
            CompanyMembership.invited_email == email,
        )
        .with_for_update()
    )
    if membership is not None and membership.status != MembershipStatus.REVOKED:
        raise ConflictError("This email already has a membership or invitation")

    if membership is None:
        membership = CompanyMembership(
            company_id=company.id,
            user_id=existing_user.id if existing_user else None,
            invited_email=email,
            role=payload.role,
            status=MembershipStatus.INVITED,
            invited_by=actor.id,
        )
        db.add(membership)
    else:
        membership.user_id = existing_user.id if existing_user else None
        membership.role = payload.role
        membership.status = MembershipStatus.INVITED
        membership.invited_by = actor.id

    try:
        db.flush()
        db.add(
            AuditLog(
                company_id=company.id,
                user_id=actor.id,
                action="MEMBER_INVITED",
                entity_type="CompanyMembership",
                entity_id=membership.id,
                details={"email": email, "role": payload.role.value},
            )
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise ConflictError("This email already has a membership or invitation") from error
    db.refresh(membership)
    return membership


def accept_invitation(
    db: Session,
    membership_id: UUID,
    user: User,
) -> CompanyMembership:
    membership = db.scalar(
        select(CompanyMembership)
        .where(CompanyMembership.id == membership_id)
        .with_for_update()
    )
    if membership is None:
        raise NotFoundError("Invitation not found")
    if membership.status != MembershipStatus.INVITED:
        raise ConflictError("Invitation is no longer pending")
    if membership.invited_email.lower() != user.email.lower():
        raise AuthorizationError("Invitation belongs to another email address")
    if membership.user_id is not None and membership.user_id != user.id:
        raise AuthorizationError("Invitation is linked to another user")
    company = db.get(Company, membership.company_id)
    if company is None or not company.is_active:
        raise NotFoundError("Company not found")

    membership.user_id = user.id
    membership.status = MembershipStatus.ACTIVE
    db.add(
        AuditLog(
            company_id=membership.company_id,
            user_id=user.id,
            action="MEMBER_INVITATION_ACCEPTED",
            entity_type="CompanyMembership",
            entity_id=membership.id,
            details={"email": membership.invited_email},
        )
    )
    db.commit()
    db.refresh(membership)
    return membership


def update_member_role(
    db: Session,
    company: Company,
    membership_id: UUID,
    role: CompanyRole,
    actor: User,
) -> CompanyMembership:
    _lock_company(db, company.id)
    membership = _get_membership(db, company.id, membership_id)
    if (
        membership.status == MembershipStatus.ACTIVE
        and membership.role == CompanyRole.OWNER
        and role != CompanyRole.OWNER
    ):
        _ensure_another_active_owner(db, company.id, membership.id)

    old_role = membership.role
    membership.role = role
    db.add(
        AuditLog(
            company_id=company.id,
            user_id=actor.id,
            action="MEMBER_ROLE_UPDATED",
            entity_type="CompanyMembership",
            entity_id=membership.id,
            details={"old_role": old_role.value, "new_role": role.value},
        )
    )
    db.commit()
    db.refresh(membership)
    return membership


def revoke_membership(
    db: Session,
    company: Company,
    membership_id: UUID,
    actor: User,
) -> CompanyMembership:
    _lock_company(db, company.id)
    membership = _get_membership(db, company.id, membership_id)
    if membership.status == MembershipStatus.REVOKED:
        raise ConflictError("Membership is already revoked")
    if (
        membership.status == MembershipStatus.ACTIVE
        and membership.role == CompanyRole.OWNER
    ):
        _ensure_another_active_owner(db, company.id, membership.id)

    membership.status = MembershipStatus.REVOKED
    db.add(
        AuditLog(
            company_id=company.id,
            user_id=actor.id,
            action="MEMBER_REVOKED",
            entity_type="CompanyMembership",
            entity_id=membership.id,
            details={"email": membership.invited_email},
        )
    )
    db.commit()
    db.refresh(membership)
    return membership


def _lock_company(db: Session, company_id: UUID) -> None:
    locked_company = db.scalar(
        select(Company)
        .where(Company.id == company_id, Company.is_active.is_(True))
        .with_for_update()
    )
    if locked_company is None:
        raise NotFoundError("Company not found")


def _get_membership(
    db: Session,
    company_id: UUID,
    membership_id: UUID,
) -> CompanyMembership:
    membership = db.scalar(
        select(CompanyMembership)
        .where(
            CompanyMembership.id == membership_id,
            CompanyMembership.company_id == company_id,
        )
        .with_for_update()
    )
    if membership is None:
        raise NotFoundError("Membership not found")
    return membership


def _ensure_another_active_owner(
    db: Session,
    company_id: UUID,
    membership_id: UUID,
) -> None:
    owner_count = db.scalar(
        select(func.count())
        .select_from(CompanyMembership)
        .where(
            CompanyMembership.company_id == company_id,
            CompanyMembership.role == CompanyRole.OWNER,
            CompanyMembership.status == MembershipStatus.ACTIVE,
            CompanyMembership.id != membership_id,
        )
    )
    if not owner_count:
        raise BusinessRuleError("A company must retain at least one active owner")
