from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user,
    require_admin,
    require_permission,
)
from app.core.database import get_db
from app.models.company import Company
from app.models.user import User
from app.models.voucher import VoucherType
from app.schemas.vouchers import (
    AccountingVoucherCreate,
    ItemVoucherCreate,
    NoteVoucherCreate,
    VoucherListResponse,
    VoucherResponse,
    VoucherReverseRequest,
)
from app.services import voucher_service


router = APIRouter(prefix="/vouchers", tags=["vouchers"])


@router.post("/sales", response_model=VoucherResponse, status_code=status.HTTP_201_CREATED)
def post_sales(
    payload: ItemVoucherCreate,
    company: Company = Depends(require_permission("voucher:sales")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return voucher_service.post_item_voucher(
        db,
        company_id=company.id,
        user_id=current_user.id,
        voucher_type=VoucherType.SALES,
        payload=payload,
    )


@router.post(
    "/purchases",
    response_model=VoucherResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_purchase(
    payload: ItemVoucherCreate,
    company: Company = Depends(require_permission("voucher:accounting")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return voucher_service.post_item_voucher(
        db,
        company_id=company.id,
        user_id=current_user.id,
        voucher_type=VoucherType.PURCHASE,
        payload=payload,
    )


@router.post(
    "/credit-notes",
    response_model=VoucherResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_credit_note(
    payload: NoteVoucherCreate,
    company: Company = Depends(require_permission("voucher:sales")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return voucher_service.post_note_voucher(
        db,
        company_id=company.id,
        user_id=current_user.id,
        note_type=VoucherType.CREDIT_NOTE,
        payload=payload,
    )


@router.post(
    "/debit-notes",
    response_model=VoucherResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_debit_note(
    payload: NoteVoucherCreate,
    company: Company = Depends(require_permission("voucher:accounting")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return voucher_service.post_note_voucher(
        db,
        company_id=company.id,
        user_id=current_user.id,
        note_type=VoucherType.DEBIT_NOTE,
        payload=payload,
    )


@router.post(
    "/accounting",
    response_model=VoucherResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_accounting(
    payload: AccountingVoucherCreate,
    company: Company = Depends(require_permission("voucher:accounting")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return voucher_service.post_accounting_voucher(
        db,
        company_id=company.id,
        user_id=current_user.id,
        payload=payload,
    )


@router.get("", response_model=list[VoucherListResponse])
def get_vouchers(
    voucher_type: VoucherType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    party_ledger_id: UUID | None = None,
    include_reversed: bool = False,
    company: Company = Depends(require_permission("voucher:read")),
    db: Session = Depends(get_db),
):
    return voucher_service.list_vouchers(
        db,
        company.id,
        voucher_type=voucher_type,
        date_from=date_from,
        date_to=date_to,
        party_ledger_id=party_ledger_id,
        include_reversed=include_reversed,
    )


@router.get("/{voucher_id}", response_model=VoucherResponse)
def get_voucher(
    voucher_id: UUID,
    company: Company = Depends(require_permission("voucher:read")),
    db: Session = Depends(get_db),
) -> dict:
    return voucher_service.get_voucher(db, company.id, voucher_id)


@router.post(
    "/{voucher_id}/reverse",
    response_model=VoucherResponse,
)
def reverse(
    voucher_id: UUID,
    payload: VoucherReverseRequest,
    company: Company = Depends(require_permission("voucher:reverse")),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    return voucher_service.reverse_voucher(
        db,
        company_id=company.id,
        user_id=current_user.id,
        voucher_id=voucher_id,
        payload=payload,
    )
