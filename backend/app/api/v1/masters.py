from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_permission
from app.core.database import get_db
from app.models.company import Company
from app.models.user import User
from app.schemas.masters import (
    AccountGroupCreate,
    AccountGroupResponse,
    LedgerCreate,
    LedgerResponse,
    LedgerUpdate,
    StockGroupCreate,
    StockGroupResponse,
    StockItemCreate,
    StockItemResponse,
    StockItemUpdate,
    UnitCreate,
    UnitResponse,
)
from app.services import master_service


router = APIRouter(prefix="/masters", tags=["masters"])


@router.get("/groups", response_model=list[AccountGroupResponse])
def get_groups(
    search: str | None = None,
    company: Company = Depends(require_permission("masters:read")),
    db: Session = Depends(get_db),
):
    return master_service.list_groups(db, company.id, search)


@router.post(
    "/groups",
    response_model=AccountGroupResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_group(
    payload: AccountGroupCreate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
):
    return master_service.create_group(db, company.id, payload)


@router.get("/ledgers", response_model=list[LedgerResponse])
def get_ledgers(
    search: str | None = None,
    group_id: UUID | None = None,
    include_inactive: bool = False,
    company: Company = Depends(require_permission("masters:read")),
    db: Session = Depends(get_db),
):
    return master_service.list_ledgers(
        db, company.id, search, group_id, include_inactive
    )


@router.post(
    "/ledgers",
    response_model=LedgerResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_ledger(
    payload: LedgerCreate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
):
    return master_service.create_ledger(db, company.id, payload)


@router.get("/ledgers/{ledger_id}", response_model=LedgerResponse)
def get_ledger(
    ledger_id: UUID,
    company: Company = Depends(require_permission("masters:read")),
    db: Session = Depends(get_db),
):
    return master_service.get_ledger(db, company.id, ledger_id)


@router.patch("/ledgers/{ledger_id}", response_model=LedgerResponse)
def patch_ledger(
    ledger_id: UUID,
    payload: LedgerUpdate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
):
    return master_service.update_ledger(db, company.id, ledger_id, payload)


@router.delete("/ledgers/{ledger_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ledger(
    ledger_id: UUID,
    company: Company = Depends(require_permission("masters:write")),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    master_service.deactivate_ledger(db, company.id, ledger_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/units", response_model=list[UnitResponse])
def get_units(
    search: str | None = None,
    company: Company = Depends(require_permission("masters:read")),
    db: Session = Depends(get_db),
):
    return master_service.list_units(db, company.id, search)


@router.post(
    "/units",
    response_model=UnitResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_unit(
    payload: UnitCreate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
):
    return master_service.create_unit(db, company.id, payload)


@router.get("/stock-groups", response_model=list[StockGroupResponse])
def get_stock_groups(
    search: str | None = None,
    company: Company = Depends(require_permission("masters:read")),
    db: Session = Depends(get_db),
):
    return master_service.list_stock_groups(db, company.id, search)


@router.post(
    "/stock-groups",
    response_model=StockGroupResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_stock_group(
    payload: StockGroupCreate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
):
    return master_service.create_stock_group(db, company.id, payload)


@router.get("/items", response_model=list[StockItemResponse])
def get_items(
    search: str | None = None,
    stock_group_id: UUID | None = None,
    include_inactive: bool = False,
    company: Company = Depends(require_permission("masters:read")),
    db: Session = Depends(get_db),
):
    return master_service.list_stock_items(
        db, company.id, search, stock_group_id, include_inactive
    )


@router.post(
    "/items",
    response_model=StockItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_item(
    payload: StockItemCreate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
):
    return master_service.create_stock_item(db, company, payload)


@router.get("/items/{item_id}", response_model=StockItemResponse)
def get_item(
    item_id: UUID,
    company: Company = Depends(require_permission("masters:read")),
    db: Session = Depends(get_db),
):
    return master_service.get_stock_item(db, company.id, item_id)


@router.patch("/items/{item_id}", response_model=StockItemResponse)
def patch_item(
    item_id: UUID,
    payload: StockItemUpdate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
):
    return master_service.update_stock_item(db, company.id, item_id, payload)


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: UUID,
    company: Company = Depends(require_permission("masters:write")),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    master_service.deactivate_stock_item(db, company.id, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
