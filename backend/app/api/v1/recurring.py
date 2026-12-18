from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.models.company import Company
from app.models.recurring import RecurringStatus
from app.models.user import User
from app.schemas.recurring import (
    RecurringBatchRunResponse,
    RecurringRunResponse,
    RecurringTemplateCreate,
    RecurringTemplateResponse,
    RecurringTemplateUpdate,
)
from app.services import recurring_service


router = APIRouter(prefix="/recurring-templates", tags=["recurring-templates"])


@router.post(
    "",
    response_model=RecurringTemplateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_template(
    payload: RecurringTemplateCreate,
    company: Company = Depends(require_permission("voucher:accounting")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return recurring_service.create_template(
        db,
        company_id=company.id,
        user_id=current_user.id,
        payload=payload,
    )


@router.get("", response_model=list[RecurringTemplateResponse])
def list_templates(
    status: RecurringStatus | None = None,
    due_only: bool = False,
    as_of_date: date | None = None,
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
):
    return recurring_service.list_templates(
        db,
        company.id,
        status=status,
        due_only=due_only,
        as_of_date=as_of_date,
    )


@router.get("/{template_id}", response_model=RecurringTemplateResponse)
def get_template(
    template_id: UUID,
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
):
    return recurring_service.get_template(db, company.id, template_id)


@router.patch("/{template_id}", response_model=RecurringTemplateResponse)
def update_template(
    template_id: UUID,
    payload: RecurringTemplateUpdate,
    company: Company = Depends(require_permission("voucher:accounting")),
    db: Session = Depends(get_db),
):
    return recurring_service.update_template(
        db,
        company_id=company.id,
        template_id=template_id,
        payload=payload,
    )


@router.post("/{template_id}/run", response_model=RecurringRunResponse)
def run_template(
    template_id: UUID,
    run_date: date | None = None,
    company: Company = Depends(require_permission("voucher:accounting")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return recurring_service.run_template(
        db,
        company_id=company.id,
        user_id=current_user.id,
        template_id=template_id,
        run_date=run_date,
    )


@router.post("/run-due", response_model=RecurringBatchRunResponse)
def run_due_templates(
    as_of_date: date | None = None,
    company: Company = Depends(require_permission("voucher:accounting")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {
        "results": recurring_service.run_due_templates(
            db,
            company_id=company.id,
            user_id=current_user.id,
            as_of_date=as_of_date,
        )
    }
