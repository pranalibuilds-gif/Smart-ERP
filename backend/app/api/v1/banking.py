from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.models.banking import BankStatementLine
from app.models.banking import ChequeRecord
from app.models.company import Company
from app.models.user import User
from app.schemas.banking import (
    BrsSummaryResponse,
    MatchRequest,
    StatementImportResponse,
    ChequeCreate,
    ChequeStatusUpdate,
    ChequeResponse,
)
from app.services import banking_service


router = APIRouter(prefix="/banking", tags=["banking"])


@router.post("/cheques", response_model=ChequeResponse, status_code=201)
def create_cheque(
    payload: ChequeCreate,
    company: Company = Depends(require_permission("banking:write")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChequeRecord:
    return banking_service.create_cheque(
        db, company=company, user_id=current_user.id, payload=payload
    )


@router.get("/cheques")
def list_cheques(
    bank_ledger_id: UUID | None = None,
    status: str | None = None,
    cheque_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    is_pdc: bool | None = None,
    company: Company = Depends(require_permission("banking:read")),
    db: Session = Depends(get_db),
):
    query = select(ChequeRecord).where(ChequeRecord.company_id == company.id)
    if bank_ledger_id:
        query = query.where(ChequeRecord.bank_ledger_id == bank_ledger_id)
    if status:
        query = query.where(ChequeRecord.status == status)
    if cheque_type:
        query = query.where(ChequeRecord.cheque_type == cheque_type)
    if date_from:
        query = query.where(ChequeRecord.cheque_date >= date_from)
    if date_to:
        query = query.where(ChequeRecord.cheque_date <= date_to)
    rows = list(db.scalars(query.order_by(ChequeRecord.cheque_date)))
    if is_pdc is not None:
        today = date.today()
        rows = [row for row in rows if (row.cheque_date > today) == is_pdc]
    return rows


@router.get("/cheques/{cheque_id}", response_model=ChequeResponse)
def get_cheque(
    cheque_id: UUID,
    company: Company = Depends(require_permission("banking:read")),
    db: Session = Depends(get_db),
) -> ChequeRecord:
    return banking_service.get_cheque(db, company, cheque_id)


@router.post("/cheques/{cheque_id}/status", response_model=ChequeResponse)
def update_cheque_status(
    cheque_id: UUID,
    payload: ChequeStatusUpdate,
    company: Company = Depends(require_permission("banking:write")),
    db: Session = Depends(get_db),
) -> ChequeRecord:
    return banking_service.update_cheque_status(
        db, company=company, cheque_id=cheque_id, payload=payload
    )


@router.post("/statements/import", response_model=StatementImportResponse)
async def import_statement(
    bank_ledger_id: UUID,
    file: UploadFile = File(...),
    company: Company = Depends(require_permission("banking:write")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StatementImportResponse:
    return banking_service.import_csv_statement(
        db,
        company=company,
        user_id=current_user.id,
        bank_ledger_id=bank_ledger_id,
        csv_bytes=await file.read(),
    )


@router.get("/statements")
def list_statements(
    bank_ledger_id: UUID,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    company: Company = Depends(require_permission("banking:read")),
    db: Session = Depends(get_db),
):
    query = select(BankStatementLine).where(
        BankStatementLine.company_id == company.id,
        BankStatementLine.bank_ledger_id == bank_ledger_id,
    )
    if status:
        query = query.where(BankStatementLine.status == status)
    if date_from:
        query = query.where(BankStatementLine.txn_date >= date_from)
    if date_to:
        query = query.where(BankStatementLine.txn_date <= date_to)
    return list(db.scalars(query.order_by(BankStatementLine.txn_date)))


@router.post("/statements/{line_id}/match")
def match_statement(
    line_id: UUID,
    payload: MatchRequest,
    company: Company = Depends(require_permission("banking:write")),
    db: Session = Depends(get_db),
):
    return banking_service.match_statement_line(
        db,
        company=company,
        line_id=line_id,
        voucher_entry_id=payload.voucher_entry_id,
        cleared_date=payload.cleared_date,
    )


@router.post("/statements/{line_id}/unmatch")
def unmatch_statement(
    line_id: UUID,
    company: Company = Depends(require_permission("banking:write")),
    db: Session = Depends(get_db),
):
    return banking_service.unmatch_statement_line(db, company, line_id)


@router.post("/statements/{line_id}/ignore")
def ignore_statement(
    line_id: UUID,
    company: Company = Depends(require_permission("banking:write")),
    db: Session = Depends(get_db),
):
    return banking_service.ignore_statement_line(db, company, line_id)


@router.get("/reconciliation-summary", response_model=BrsSummaryResponse)
def reconciliation_summary(
    bank_ledger_id: UUID,
    as_of_date: date | None = None,
    company: Company = Depends(require_permission("banking:read")),
    db: Session = Depends(get_db),
) -> BrsSummaryResponse:
    return banking_service.get_brs_summary(
        db,
        company,
        bank_ledger_id,
        as_of_date or company.fy_end,
    )
