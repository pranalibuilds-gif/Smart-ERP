from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.models.company import Company
from app.models.membership import CompanyMembership
from app.models.user import User
from app.schemas.members import (
    MembershipInvite,
    MembershipResponse,
    MembershipRoleUpdate,
)
from app.services import membership_service


router = APIRouter(prefix="/members", tags=["members"])


@router.get("", response_model=list[MembershipResponse])
def list_members(
    company: Company = Depends(require_permission("members:read")),
    db: Session = Depends(get_db),
) -> list[CompanyMembership]:
    return membership_service.list_memberships(db, company.id)


@router.post(
    "/invite",
    response_model=MembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
def invite_member(
    payload: MembershipInvite,
    company: Company = Depends(require_permission("members:manage")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyMembership:
    return membership_service.invite_member(db, company, current_user, payload)


@router.post(
    "/invitations/{membership_id}/accept",
    response_model=MembershipResponse,
)
def accept_invitation(
    membership_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyMembership:
    return membership_service.accept_invitation(db, membership_id, current_user)


@router.patch("/{membership_id}", response_model=MembershipResponse)
def update_member(
    membership_id: UUID,
    payload: MembershipRoleUpdate,
    company: Company = Depends(require_permission("members:manage")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyMembership:
    return membership_service.update_member_role(
        db, company, membership_id, payload.role, current_user
    )


@router.delete(
    "/{membership_id}",
    response_model=MembershipResponse,
)
def revoke_member(
    membership_id: UUID,
    company: Company = Depends(require_permission("members:manage")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyMembership:
    return membership_service.revoke_membership(
        db, company, membership_id, current_user
    )
