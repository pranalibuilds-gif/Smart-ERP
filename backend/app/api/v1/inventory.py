from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models.accounting import Ledger
from app.models.company import Company
from app.models.inventory import InventoryTransaction, StockItem, StockLayer
from app.models.inventory import Warehouse
from app.models.user import User
from app.models.voucher import Voucher, VoucherEntry, VoucherType
from app.schemas.inventory import (
    InventoryMovementResponse,
    InventoryValuationResponse,
    StockAdjustmentCreate,
    StockAdjustmentResponse,
    StockLayerResponse,
    StockTransferCreate,
    StockTransferResponse,
    WarehouseCreate,
    WarehouseResponse,
    WarehouseUpdate,
)
from app.services import inventory_service


router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.get("/stock-layers", response_model=list[StockLayerResponse])
def get_stock_layers(
    item_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    company: Company = Depends(require_permission("inventory:read")),
    db: Session = Depends(get_db),
):
    query = (
        select(StockLayer, StockItem.name, StockItem.sku)
        .join(StockItem, StockItem.id == StockLayer.item_id)
        .where(
            StockLayer.company_id == company.id,
            StockItem.company_id == company.id,
            StockLayer.remaining_qty > 0,
        )
    )
    if item_id is not None:
        query = query.where(StockLayer.item_id == item_id)
    if warehouse_id is not None:
        query = query.where(StockLayer.warehouse_id == warehouse_id)
    rows = db.execute(
        query.order_by(
            StockLayer.received_date,
            StockLayer.created_at,
            StockLayer.id,
        )
    )
    return [
        {
            "id": layer.id,
            "item_id": layer.item_id,
            "warehouse_id": layer.warehouse_id,
            "item_name": item_name,
            "sku": sku,
            "source_voucher_id": layer.source_voucher_id,
            "received_date": layer.received_date,
            "initial_qty": layer.initial_qty,
            "remaining_qty": layer.remaining_qty,
            "unit_cost": layer.unit_cost,
            "remaining_value": (layer.remaining_qty * layer.unit_cost).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_UP
            ),
        }
        for layer, item_name, sku in rows
    ]


@router.get("/movements", response_model=list[InventoryMovementResponse])
def get_movements(
    item_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    company: Company = Depends(require_permission("inventory:read")),
    db: Session = Depends(get_db),
):
    if start_date is not None and end_date is not None and start_date > end_date:
        raise BusinessRuleError("start_date must be on or before end_date")
    query = (
        select(InventoryTransaction, Voucher, StockItem.name)
        .join(Voucher, Voucher.id == InventoryTransaction.voucher_id)
        .join(StockItem, StockItem.id == InventoryTransaction.item_id)
        .where(
            InventoryTransaction.company_id == company.id,
            Voucher.company_id == company.id,
            StockItem.company_id == company.id,
        )
    )
    if item_id is not None:
        query = query.where(InventoryTransaction.item_id == item_id)
    if warehouse_id is not None:
        query = query.where(InventoryTransaction.warehouse_id == warehouse_id)
    if start_date is not None:
        query = query.where(Voucher.voucher_date >= start_date)
    if end_date is not None:
        query = query.where(Voucher.voucher_date <= end_date)
    rows = db.execute(
        query.order_by(
            Voucher.voucher_date,
            InventoryTransaction.created_at,
            InventoryTransaction.id,
        )
    )
    return [
        {
            "id": movement.id,
            "voucher_id": movement.voucher_id,
            "voucher_number": voucher.voucher_number,
            "voucher_date": voucher.voucher_date,
            "item_id": movement.item_id,
            "warehouse_id": movement.warehouse_id,
            "item_name": item_name,
            "direction": movement.direction.value,
            "quantity": movement.quantity,
            "rate": movement.rate,
            "total_value": movement.total_value,
        }
        for movement, voucher, item_name in rows
    ]


@router.get("/valuation", response_model=list[InventoryValuationResponse])
def get_valuation(
    item_id: UUID | None = None,
    warehouse_id: UUID | None = None,
    company: Company = Depends(require_permission("inventory:read")),
    db: Session = Depends(get_db),
):
    return inventory_service.get_item_fifo_valuation(
        db, company_id=company.id, item_id=item_id, warehouse_id=warehouse_id
    )


@router.get("/warehouses", response_model=list[WarehouseResponse])
def get_warehouses(
    company: Company = Depends(require_permission("masters:read")),
    db: Session = Depends(get_db),
) -> list[Warehouse]:
    return inventory_service.list_warehouses(db, company.id)


@router.post(
    "/warehouses",
    response_model=WarehouseResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_warehouse(
    payload: WarehouseCreate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
) -> Warehouse:
    return inventory_service.create_warehouse(db, company.id, payload)


@router.patch(
    "/warehouses/{warehouse_id}",
    response_model=WarehouseResponse,
)
def patch_warehouse(
    warehouse_id: UUID,
    payload: WarehouseUpdate,
    company: Company = Depends(require_permission("masters:write")),
    db: Session = Depends(get_db),
) -> Warehouse:
    return inventory_service.update_warehouse(
        db, company.id, warehouse_id, payload
    )


@router.post(
    "/transfers",
    response_model=StockTransferResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_stock_transfer(
    payload: StockTransferCreate,
    company: Company = Depends(require_permission("inventory:write")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return inventory_service.transfer_stock(
        db,
        company_id=company.id,
        user_id=current_user.id,
        payload=payload,
    )


@router.post(
    "/adjustments",
    response_model=StockAdjustmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_stock_adjustment(
    payload: StockAdjustmentCreate,
    company: Company = Depends(require_permission("inventory:write")),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    locked_company = db.scalar(
        select(Company)
        .where(Company.id == company.id, Company.is_active.is_(True))
        .with_for_update()
    )
    if locked_company is None:
        raise NotFoundError("Active company not found")
    if not company.fy_start <= payload.voucher_date <= company.fy_end:
        raise BusinessRuleError("Adjustment date is outside the company's financial year")

    ledgers = list(
        db.scalars(
            select(Ledger).where(
                Ledger.company_id == company.id,
                Ledger.id.in_(
                    [payload.expense_ledger_id, payload.inventory_ledger_id]
                ),
                Ledger.is_active.is_(True),
            )
        )
    )
    if len(ledgers) != 2:
        raise NotFoundError("Adjustment ledgers must be active and belong to this company")

    voucher = Voucher(
        company_id=company.id,
        voucher_type=VoucherType.JOURNAL,
        voucher_number=payload.voucher_number,
        voucher_date=payload.voucher_date,
        narration=payload.narration or "Manual stock adjustment",
        total_amount=0,
        created_by=current_user.id,
    )
    db.add(voucher)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        constraint_name = getattr(
            getattr(error.orig, "diag", None), "constraint_name", ""
        )
        if constraint_name == "uq_voucher_company_type_number":
            raise ConflictError("Voucher number already exists for this type") from error
        raise

    movement, fifo_cost = inventory_service.record_stock_out(
        db,
        company_id=company.id,
        voucher_id=voucher.id,
        item_id=payload.item_id,
        warehouse_id=payload.warehouse_id,
        movement_date=payload.voucher_date,
        quantity=payload.quantity,
    )
    voucher.total_amount = fifo_cost
    db.add_all(
        [
            VoucherEntry(
                voucher_id=voucher.id,
                ledger_id=payload.expense_ledger_id,
                debit_amount=fifo_cost,
                credit_amount=0,
            ),
            VoucherEntry(
                voucher_id=voucher.id,
                ledger_id=payload.inventory_ledger_id,
                debit_amount=0,
                credit_amount=fifo_cost,
            ),
        ]
    )
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        constraint_name = getattr(
            getattr(error.orig, "diag", None), "constraint_name", ""
        )
        if constraint_name == "uq_voucher_company_type_number":
            raise ConflictError("Voucher number already exists for this type") from error
        raise
    return {
        "voucher_id": voucher.id,
        "voucher_number": voucher.voucher_number,
        "inventory_transaction_id": movement.id,
        "quantity": movement.quantity,
        "total_value": fifo_cost,
    }
