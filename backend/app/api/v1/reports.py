from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.database import get_db
from app.models.company import Company
from app.schemas.reports import (
    BalanceSheetResponse,
    LedgerStatementResponse,
    ProfitAndLossResponse,
    StockSummaryResponse,
    TrialBalanceResponse,
    GstRegisterResponse,
    GstSummaryResponse,
)
from app.services import report_service


router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/gst-register", response_model=GstRegisterResponse)
def gst_register(
    date_from: date | None = None,
    date_to: date | None = None,
    section: str = "all",
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
) -> GstRegisterResponse:
    return report_service.get_gst_register(
        db, company, date_from, date_to, section
    )


@router.get("/gst-summary", response_model=GstSummaryResponse)
def gst_summary(
    date_from: date | None = None,
    date_to: date | None = None,
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
) -> GstSummaryResponse:
    return report_service.get_gst_summary(db, company, date_from, date_to)


@router.get("/trial-balance", response_model=TrialBalanceResponse)
def trial_balance(
    as_of_date: date | None = None,
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
) -> TrialBalanceResponse:
    return report_service.get_trial_balance(db, company, as_of_date)


@router.get("/profit-loss", response_model=ProfitAndLossResponse)
def profit_and_loss(
    as_of_date: date | None = None,
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
) -> ProfitAndLossResponse:
    return report_service.get_profit_and_loss(db, company, as_of_date)


@router.get("/balance-sheet", response_model=BalanceSheetResponse)
def balance_sheet(
    as_of_date: date | None = None,
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
) -> BalanceSheetResponse:
    return report_service.get_balance_sheet(db, company, as_of_date)


@router.get("/stock-summary", response_model=StockSummaryResponse)
def stock_summary(
    as_of_date: date | None = None,
    warehouse_id: UUID | None = None,
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
) -> StockSummaryResponse:
    return report_service.get_stock_summary(
        db, company, as_of_date, warehouse_id
    )


@router.get(
    "/ledgers/{ledger_id}/statement",
    response_model=LedgerStatementResponse,
)
def ledger_statement(
    ledger_id: UUID,
    date_from: date | None = None,
    as_of_date: date | None = None,
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
) -> LedgerStatementResponse:
    return report_service.get_ledger_statement(
        db,
        company,
        ledger_id,
        date_from=date_from,
        as_of_date=as_of_date,
    )
