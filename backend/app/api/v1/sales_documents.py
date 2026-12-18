from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.models.company import Company
from app.models.sales_document import (
    SalesDocument,
    SalesDocumentLine,
    SalesDocumentStatus,
    SalesDocumentType,
)
from app.models.user import User
from app.schemas.sales_documents import (
    ConversionRequest,
    SalesDocumentCreate,
    SalesDocumentUpdate,
    StatusUpdate,
)
from app.services import sales_document_service


router = APIRouter(prefix="/sales-documents", tags=["sales-documents"])


@router.post("", status_code=201)
def create_document(
    payload: SalesDocumentCreate,
    company: Company = Depends(require_permission("sales_docs:write")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return sales_document_service.create_document(
        db, company=company, user_id=current_user.id, payload=payload
    )


@router.get("")
def list_documents(
    document_type: SalesDocumentType | None = None,
    status: SalesDocumentStatus | None = None,
    party_ledger_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    company: Company = Depends(require_permission("sales_docs:read")),
    db: Session = Depends(get_db),
):
    query = select(SalesDocument).where(SalesDocument.company_id == company.id)
    if document_type:
        query = query.where(SalesDocument.document_type == document_type)
    if status:
        query = query.where(SalesDocument.status == status)
    if party_ledger_id:
        query = query.where(SalesDocument.party_ledger_id == party_ledger_id)
    if date_from:
        query = query.where(SalesDocument.document_date >= date_from)
    if date_to:
        query = query.where(SalesDocument.document_date <= date_to)
    return list(db.scalars(query.order_by(SalesDocument.document_date.desc())))


@router.get("/{document_id}")
def get_document(
    document_id: UUID,
    company: Company = Depends(require_permission("sales_docs:read")),
    db: Session = Depends(get_db),
):
    doc = sales_document_service.get_document(db, company, document_id)
    lines = list(
        db.scalars(
            select(SalesDocumentLine).where(
                SalesDocumentLine.document_id == document_id
            )
        )
    )
    return {"document": doc, "lines": lines}


@router.patch("/{document_id}")
def update_document(
    document_id: UUID,
    payload: SalesDocumentUpdate,
    company: Company = Depends(require_permission("sales_docs:write")),
    db: Session = Depends(get_db),
):
    return sales_document_service.update_draft(db, company, document_id, payload)


@router.post("/{document_id}/status")
def transition_status(
    document_id: UUID,
    payload: StatusUpdate,
    company: Company = Depends(require_permission("sales_docs:write")),
    db: Session = Depends(get_db),
):
    return sales_document_service.transition_status(db, company, document_id, payload.status)


@router.post("/{document_id}/convert")
def convert_document(
    document_id: UUID,
    payload: ConversionRequest,
    company: Company = Depends(require_permission("sales_docs:write")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return sales_document_service.convert_document(
        db,
        company=company,
        user_id=current_user.id,
        document_id=document_id,
        voucher_date=payload.voucher_date,
    )
