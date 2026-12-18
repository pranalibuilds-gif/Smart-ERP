from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_company,
    get_current_user,
    require_admin,
    require_company_permission,
)
from app.core.database import get_db
from app.models.company import Company
from app.models.user import User
from app.core.exceptions import NotFoundError
from app.schemas.company import CompanyCreate, CompanyResponse, CompanyUpdate
from app.services.company_service import (
    create_company,
    get_owned_company,
    list_companies,
    soft_delete_company,
    update_company,
)


router = APIRouter(prefix="/companies", tags=["companies"])


@router.post("", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
def create(
    payload: CompanyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Company:
    return create_company(db, current_user, payload)


@router.get("", response_model=list[CompanyResponse])
def list_user_companies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Company]:
    return list_companies(db, current_user)


@router.get("/{company_id}", response_model=CompanyResponse)
def get_company(
    company_id: UUID,
    current_company: Company = Depends(get_current_company),
) -> Company:
    if current_company.id != company_id:
        raise NotFoundError("Company not found")
    return current_company


@router.patch("/{company_id}", response_model=CompanyResponse)
def patch_company(
    company_id: UUID,
    payload: CompanyUpdate,
    _company: Company = Depends(require_company_permission("company:manage")),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Company:
    return update_company(db, current_user, company_id, payload)


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_company(
    company_id: UUID,
    _company: Company = Depends(require_company_permission("company:manage")),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    soft_delete_company(db, current_user, company_id)
