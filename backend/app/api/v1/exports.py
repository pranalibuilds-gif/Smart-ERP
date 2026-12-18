from datetime import date
from io import BytesIO
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.documents.excel_export import generate_report_excel
from app.documents.pdf_invoice import generate_invoice_pdf
from app.models.company import Company
from app.models.outbox import EmailOutbox
from app.models.user import User
from app.models.voucher import Voucher, VoucherType
from app.schemas.exports import (
    EmailOutboxResponse,
    InvoiceEmailRequest,
    InvoiceEmailResponse,
)
from app.schemas.reports import (
    BalanceSheetResponse,
    ProfitAndLossResponse,
    ReportType,
    StockSummaryResponse,
    TrialBalanceResponse,
    GstRegisterResponse,
    GstSummaryResponse,
)
from app.services import report_service
from app.services.outbox_service import enqueue_email


router = APIRouter(prefix="/exports", tags=["exports"])
XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


@router.get("/invoices/{voucher_id}/pdf")
def invoice_pdf(
    voucher_id: UUID,
    company: Company = Depends(require_permission("voucher:read")),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    voucher = db.scalar(
        select(Voucher).where(
            Voucher.id == voucher_id,
            Voucher.company_id == company.id,
        )
    )
    if voucher is None:
        raise NotFoundError("Voucher not found")
    pdf_bytes = generate_invoice_pdf(db, company, voucher.id)
    filename = f"{quote(voucher.voucher_number, safe='-_.')}.pdf"
    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reports/{report_type}/excel")
def report_excel(
    report_type: ReportType,
    as_of_date: date | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    section: str = "all",
    company: Company = Depends(require_permission("reports:read")),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    if report_type == ReportType.TRIAL_BALANCE:
        report: (
            TrialBalanceResponse
            | ProfitAndLossResponse
            | BalanceSheetResponse
            | StockSummaryResponse
        ) = report_service.get_trial_balance(db, company, as_of_date)
    elif report_type == ReportType.PROFIT_LOSS:
        report = report_service.get_profit_and_loss(db, company, as_of_date)
    elif report_type == ReportType.BALANCE_SHEET:
        report = report_service.get_balance_sheet(db, company, as_of_date)
    elif report_type == ReportType.STOCK_SUMMARY:
        report = report_service.get_stock_summary(db, company, as_of_date)
    elif report_type == ReportType.GST_REGISTER:
        report = report_service.get_gst_register(
            db, company, date_from, date_to, section
        )
    else:
        report = report_service.get_gst_summary(db, company, date_from, date_to)
    workbook_bytes = generate_report_excel(report_type, report)
    if hasattr(report, "as_of_date"):
        filename = f"{report_type.value}-{report.as_of_date.isoformat()}.xlsx"
    else:
        filename = f"{report_type.value}-{report.date_from.isoformat()}-{report.date_to.isoformat()}.xlsx"
    return StreamingResponse(
        BytesIO(workbook_bytes),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/invoices/{voucher_id}/email",
    response_model=InvoiceEmailResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def email_invoice(
    voucher_id: UUID,
    payload: InvoiceEmailRequest,
    company: Company = Depends(require_permission("voucher:email")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceEmailResponse:
    voucher = db.scalar(
        select(Voucher).where(
            Voucher.id == voucher_id,
            Voucher.company_id == company.id,
        )
    )
    if voucher is None:
        raise NotFoundError("Voucher not found")
    if voucher.voucher_type not in {VoucherType.SALES, VoucherType.CREDIT_NOTE}:
        raise BusinessRuleError("Only sales invoices and credit notes can be emailed")
    outbox = enqueue_email(
        db,
        company_id=company.id,
        to_email=str(payload.recipient_email),
        subject=f"{voucher.voucher_type.value} {voucher.voucher_number}",
        body_text=f"Please find attached {voucher.voucher_type.value.lower()} {voucher.voucher_number}.",
        attachment_type="sales_invoice_pdf",
        attachment_entity_id=voucher.id,
        created_by=current_user.id,
    )
    db.commit()
    return InvoiceEmailResponse(
        status="queued",
        voucher_id=voucher.id,
        voucher_number=voucher.voucher_number,
        recipient_email=payload.recipient_email,
        detail=f"Email queued for delivery (outbox {outbox.id}).",
    )


@router.get("/outbox", response_model=list[EmailOutboxResponse])
def list_email_outbox(
    company: Company = Depends(require_permission("voucher:accounting")),
    db: Session = Depends(get_db),
) -> list[EmailOutbox]:
    return list(
        db.scalars(
            select(EmailOutbox)
            .where(EmailOutbox.company_id == company.id)
            .order_by(EmailOutbox.created_at.desc())
        )
    )
