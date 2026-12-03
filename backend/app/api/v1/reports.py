from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_company
from app.core.database import get_db
from app.models.company import Company
from app.schemas.reports import (
    BalanceSheetResponse,
    LedgerStatementResponse,
    ProfitAndLossResponse,
    StockSummaryResponse,
    TrialBalanceResponse,
)
from app.services import report_service


router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/trial-balance", response_model=TrialBalanceResponse)
def trial_balance(
    as_of_date: date | None = None,
    company: Company = Depends(get_current_company),
    db: Session = Depends(get_db),
) -> TrialBalanceResponse:
    return report_service.get_trial_balance(db, company, as_of_date)


@router.get("/profit-loss", response_model=ProfitAndLossResponse)
def profit_and_loss(
    as_of_date: date | None = None,
    company: Company = Depends(get_current_company),
    db: Session = Depends(get_db),
) -> ProfitAndLossResponse:
    return report_service.get_profit_and_loss(db, company, as_of_date)


@router.get("/balance-sheet", response_model=BalanceSheetResponse)
def balance_sheet(
    as_of_date: date | None = None,
    company: Company = Depends(get_current_company),
    db: Session = Depends(get_db),
) -> BalanceSheetResponse:
    return report_service.get_balance_sheet(db, company, as_of_date)


@router.get("/stock-summary", response_model=StockSummaryResponse)
def stock_summary(
    as_of_date: date | None = None,
    company: Company = Depends(get_current_company),
    db: Session = Depends(get_db),
) -> StockSummaryResponse:
    return report_service.get_stock_summary(db, company, as_of_date)


@router.get(
    "/ledgers/{ledger_id}/statement",
    response_model=LedgerStatementResponse,
)
def ledger_statement(
    ledger_id: UUID,
    date_from: date | None = None,
    as_of_date: date | None = None,
    company: Company = Depends(get_current_company),
    db: Session = Depends(get_db),
) -> LedgerStatementResponse:
    return report_service.get_ledger_statement(
        db,
        company,
        ledger_id,
        date_from=date_from,
        as_of_date=as_of_date,
    )
