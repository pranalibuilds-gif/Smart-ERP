from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import Numeric, cast, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    InsufficientStockError,
    NotFoundError,
    StockLayerLockedOrConsumedError,
)
from app.models.accounting import Ledger
from app.models.audit import AuditLog
from app.models.company import Company
from app.models.inventory import (
    FifoConsumption,
    FifoRestoration,
    InventoryTransaction,
    StockDirection,
    StockItem,
    StockLayer,
    Warehouse,
)
from app.models.voucher import Voucher, VoucherItemLine, VoucherType
from app.schemas.inventory import StockTransferCreate, WarehouseCreate, WarehouseUpdate


FOUR_PLACES = Decimal("0.0001")
ZERO = Decimal("0")


def _validate_positive_quantity(quantity: Decimal) -> None:
    if not quantity.is_finite() or quantity <= 0:
        raise BusinessRuleError("Quantity must be greater than zero")


def _validate_nonnegative_rate(rate: Decimal) -> None:
    if not rate.is_finite() or rate < 0:
        raise BusinessRuleError("Rate must be zero or greater")


def _money(value: Decimal) -> Decimal:
    return value.quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)


def _company_and_voucher(
    db: Session, company_id: UUID, voucher_id: UUID
) -> tuple[Company, Voucher]:
    db.flush()
    company = db.scalar(
        select(Company)
        .where(Company.id == company_id, Company.is_active.is_(True))
        .with_for_update()
    )
    if company is None:
        raise NotFoundError("Company not found")
    voucher = db.scalar(
        select(Voucher).where(
            Voucher.id == voucher_id,
            Voucher.company_id == company_id,
        )
    )
    if voucher is None:
        raise NotFoundError("Voucher not found in this company")
    if not company.fy_start <= voucher.voucher_date <= company.fy_end:
        raise BusinessRuleError("Voucher date is outside the company's financial year")
    return company, voucher


def _stock_item(
    db: Session, company_id: UUID, item_id: UUID, *, require_active: bool
) -> StockItem:
    query = select(StockItem).where(
        StockItem.id == item_id,
        StockItem.company_id == company_id,
    )
    if require_active:
        query = query.where(StockItem.is_active.is_(True))
    item = db.scalar(query)
    if item is None:
        raise NotFoundError("Active stock item not found in this company")
    return item


def resolve_warehouse_id(
    db: Session,
    company_id: UUID,
    warehouse_id: UUID | None = None,
) -> UUID:
    query = select(Warehouse.id).where(
        Warehouse.company_id == company_id,
        Warehouse.is_active.is_(True),
    )
    if warehouse_id is None:
        query = query.where(Warehouse.is_default.is_(True))
        not_found_detail = "Default warehouse not found for this company"
    else:
        query = query.where(Warehouse.id == warehouse_id)
        not_found_detail = "Active warehouse not found in this company"
    resolved_id = db.scalar(query)
    if resolved_id is None:
        raise NotFoundError(not_found_detail)
    return resolved_id


def record_stock_in(
    db: Session,
    *,
    company_id: UUID,
    voucher_id: UUID,
    item_id: UUID,
    warehouse_id: UUID | None = None,
    received_date: date,
    quantity: Decimal,
    unit_cost: Decimal,
    voucher_item_line_id: UUID | None = None,
) -> InventoryTransaction:
    _validate_positive_quantity(quantity)
    _validate_nonnegative_rate(unit_cost)
    company, voucher = _company_and_voucher(db, company_id, voucher_id)
    if received_date != voucher.voucher_date:
        raise BusinessRuleError("Stock receipt date must match its voucher date")
    warehouse_id = resolve_warehouse_id(db, company_id, warehouse_id)
    _stock_item(db, company_id, item_id, require_active=True)
    if voucher_item_line_id is not None:
        _validate_voucher_item_line(
            db, company_id, voucher_id, item_id, voucher_item_line_id
        )

    transaction = InventoryTransaction(
        company_id=company_id,
        voucher_id=voucher_id,
        item_id=item_id,
        warehouse_id=warehouse_id,
        direction=StockDirection.IN,
        voucher_item_line_id=voucher_item_line_id,
        quantity=quantity,
        rate=unit_cost,
        total_value=_money(quantity * unit_cost),
    )
    db.add(transaction)
    db.flush()
    db.add(
        StockLayer(
            company_id=company_id,
            item_id=item_id,
            warehouse_id=warehouse_id,
            source_voucher_id=voucher_id,
            source_inventory_transaction_id=transaction.id,
            received_date=received_date,
            initial_qty=quantity,
            remaining_qty=quantity,
            unit_cost=unit_cost,
        )
    )
    db.flush()
    return transaction


def record_stock_out(
    db: Session,
    *,
    company_id: UUID,
    voucher_id: UUID,
    item_id: UUID,
    warehouse_id: UUID | None = None,
    movement_date: date,
    quantity: Decimal,
    selling_or_movement_rate: Decimal | None = None,
    voucher_item_line_id: UUID | None = None,
) -> tuple[InventoryTransaction, Decimal]:
    _validate_positive_quantity(quantity)
    if selling_or_movement_rate is not None:
        _validate_nonnegative_rate(selling_or_movement_rate)
    _, voucher = _company_and_voucher(db, company_id, voucher_id)
    if movement_date != voucher.voucher_date:
        raise BusinessRuleError("Stock movement date must match its voucher date")
    warehouse_id = resolve_warehouse_id(db, company_id, warehouse_id)
    item = _stock_item(db, company_id, item_id, require_active=True)
    if voucher_item_line_id is not None:
        _validate_voucher_item_line(
            db, company_id, voucher_id, item_id, voucher_item_line_id
        )

    layers = list(
        db.scalars(
            select(StockLayer)
            .where(
                StockLayer.company_id == company_id,
                StockLayer.item_id == item_id,
                StockLayer.warehouse_id == warehouse_id,
                StockLayer.remaining_qty > 0,
                StockLayer.received_date <= movement_date,
            )
            .order_by(
                StockLayer.received_date.asc(),
                StockLayer.created_at.asc(),
                StockLayer.id.asc(),
            )
            .with_for_update()
        )
    )
    available = sum((layer.remaining_qty for layer in layers), Decimal("0"))
    if available < quantity:
        raise InsufficientStockError(
            f"Insufficient stock for {item.name}: requested {quantity}, available {available}"
        )

    remaining = quantity
    plan: list[tuple[StockLayer, Decimal]] = []
    fifo_cost = Decimal("0")
    for layer in layers:
        if remaining == 0:
            break
        take = min(remaining, layer.remaining_qty)
        if take > 0:
            plan.append((layer, take))
            fifo_cost += take * layer.unit_cost
            remaining -= take

    fifo_cost = _money(fifo_cost)
    transaction = InventoryTransaction(
        company_id=company_id,
        voucher_id=voucher_id,
        item_id=item_id,
        warehouse_id=warehouse_id,
        direction=StockDirection.OUT,
        voucher_item_line_id=voucher_item_line_id,
        quantity=quantity,
        rate=_money(fifo_cost / quantity),
        total_value=fifo_cost,
    )
    db.add(transaction)
    db.flush()
    for layer, take in plan:
        layer.remaining_qty -= take
        db.add(
            FifoConsumption(
                inventory_transaction_id=transaction.id,
                stock_layer_id=layer.id,
                quantity_consumed=take,
                unit_cost=layer.unit_cost,
            )
        )
    db.flush()
    return transaction, fifo_cost


def _validate_voucher_item_line(
    db: Session,
    company_id: UUID,
    voucher_id: UUID,
    item_id: UUID,
    voucher_item_line_id: UUID,
) -> None:
    line = db.scalar(
        select(VoucherItemLine).where(
            VoucherItemLine.id == voucher_item_line_id,
            VoucherItemLine.voucher_id == voucher_id,
            VoucherItemLine.item_id == item_id,
        )
    )
    if line is None:
        raise NotFoundError("Voucher item line not found for this movement")


def restore_from_outward_transaction(
    db: Session,
    *,
    company_id: UUID,
    reversal_voucher_id: UUID,
    original_out_tx_id: UUID,
    restore_qty: Decimal | None = None,
    voucher_item_line_id: UUID | None = None,
) -> InventoryTransaction:
    _company_and_voucher(db, company_id, reversal_voucher_id)
    original = db.scalar(
        select(InventoryTransaction)
        .where(
            InventoryTransaction.id == original_out_tx_id,
            InventoryTransaction.company_id == company_id,
            InventoryTransaction.direction == StockDirection.OUT,
        )
        .with_for_update()
    )
    if original is None:
        raise NotFoundError("Original outward inventory transaction not found")

    consumed = list(
        db.execute(
            select(FifoConsumption, StockLayer)
            .join(StockLayer, StockLayer.id == FifoConsumption.stock_layer_id)
            .where(FifoConsumption.inventory_transaction_id == original.id)
            .order_by(
                StockLayer.received_date.desc(),
                StockLayer.created_at.desc(),
                StockLayer.id.desc(),
            )
            .with_for_update()
        )
    )
    if not consumed:
        raise BusinessRuleError("Original outward transaction has no FIFO trace")

    already_restored = dict(
        db.execute(
            select(
                FifoRestoration.original_consumption_id,
                func.sum(FifoRestoration.quantity_restored),
            )
            .join(
                InventoryTransaction,
                InventoryTransaction.id
                == FifoRestoration.restoration_transaction_id,
            )
            .where(
                InventoryTransaction.company_id == company_id,
                InventoryTransaction.reverses_transaction_id == original.id,
            )
            .group_by(FifoRestoration.original_consumption_id)
        ).all()
    )
    outstanding_by_consumption = {
        consumption.id: consumption.quantity_consumed
        - already_restored.get(consumption.id, Decimal("0"))
        for consumption, _layer in consumed
    }
    available_to_restore = sum(
        outstanding_by_consumption.values(), Decimal("0")
    )
    if restore_qty is None:
        target_qty = available_to_restore
    else:
        _validate_positive_quantity(restore_qty)
        target_qty = restore_qty
    if target_qty <= 0 or target_qty > available_to_restore:
        raise BusinessRuleError(
            f"Requested restoration {target_qty} exceeds unreturned quantity {available_to_restore}"
        )

    plan: list[tuple[FifoConsumption, StockLayer, Decimal]] = []
    remaining = target_qty
    total_cost = Decimal("0")
    for consumption, layer in consumed:
        if remaining == 0:
            break
        outstanding = outstanding_by_consumption[consumption.id]
        take = min(remaining, outstanding)
        if take <= 0:
            continue
        if layer.remaining_qty + take > layer.initial_qty:
            raise BusinessRuleError("Restoration would exceed the original stock layer quantity")
        plan.append((consumption, layer, take))
        total_cost += take * consumption.unit_cost
        remaining -= take

    total_cost = _money(total_cost)
    voucher = db.get(Voucher, reversal_voucher_id)
    if voucher is None:
        raise NotFoundError("Reversal voucher not found")
    if voucher_item_line_id is not None:
        _validate_voucher_item_line(
            db, company_id, reversal_voucher_id, original.item_id, voucher_item_line_id
        )
    transaction = InventoryTransaction(
        company_id=company_id,
        voucher_id=reversal_voucher_id,
        item_id=original.item_id,
        warehouse_id=original.warehouse_id,
        direction=StockDirection.IN,
        voucher_item_line_id=voucher_item_line_id,
        quantity=target_qty,
        rate=_money(total_cost / target_qty),
        total_value=total_cost,
        reverses_transaction_id=original.id,
    )
    db.add(transaction)
    db.flush()
    for consumption, layer, take in plan:
        layer.remaining_qty += take
        db.add(
            FifoRestoration(
                restoration_transaction_id=transaction.id,
                original_consumption_id=consumption.id,
                quantity_restored=take,
                unit_cost=consumption.unit_cost,
            )
        )
    db.flush()
    return transaction


def reverse_inward_layer(
    db: Session,
    *,
    company_id: UUID,
    reversal_voucher_id: UUID,
    original_in_tx_id: UUID,
    remove_qty: Decimal | None = None,
    voucher_item_line_id: UUID | None = None,
) -> InventoryTransaction:
    _company_and_voucher(db, company_id, reversal_voucher_id)
    original = db.scalar(
        select(InventoryTransaction)
        .where(
            InventoryTransaction.id == original_in_tx_id,
            InventoryTransaction.company_id == company_id,
            InventoryTransaction.direction == StockDirection.IN,
        )
        .with_for_update()
    )
    if original is None:
        raise NotFoundError("Original inward inventory transaction not found")

    layer = db.scalar(
        select(StockLayer)
        .where(
            StockLayer.company_id == company_id,
            StockLayer.item_id == original.item_id,
            StockLayer.source_inventory_transaction_id == original.id,
        )
        .with_for_update()
    )
    if layer is None:
        raise NotFoundError("Stock layer for original inward transaction not found")

    already_removed = db.scalar(
        select(func.coalesce(func.sum(InventoryTransaction.quantity), 0)).where(
            InventoryTransaction.company_id == company_id,
            InventoryTransaction.reverses_transaction_id == original.id,
            InventoryTransaction.direction == StockDirection.OUT,
        )
    )
    outstanding = original.quantity - already_removed
    if remove_qty is None:
        target_qty = outstanding
    else:
        _validate_positive_quantity(remove_qty)
        target_qty = remove_qty
    if target_qty <= 0 or target_qty > outstanding:
        raise BusinessRuleError(
            f"Requested purchase return {target_qty} exceeds unreturned quantity {outstanding}"
        )
    if layer.remaining_qty < target_qty:
        raise StockLayerLockedOrConsumedError(
            "Cannot return or reverse purchase: stock from this batch has already been sold"
        )

    if voucher_item_line_id is not None:
        _validate_voucher_item_line(
            db, company_id, reversal_voucher_id, original.item_id, voucher_item_line_id
        )
    transaction = InventoryTransaction(
        company_id=company_id,
        voucher_id=reversal_voucher_id,
        item_id=original.item_id,
        warehouse_id=layer.warehouse_id,
        direction=StockDirection.OUT,
        voucher_item_line_id=voucher_item_line_id,
        quantity=target_qty,
        rate=layer.unit_cost,
        total_value=_money(target_qty * layer.unit_cost),
        reverses_transaction_id=original.id,
    )
    db.add(transaction)
    db.flush()
    layer.remaining_qty -= target_qty
    db.add(
        FifoConsumption(
            inventory_transaction_id=transaction.id,
            stock_layer_id=layer.id,
            quantity_consumed=target_qty,
            unit_cost=layer.unit_cost,
        )
    )
    db.flush()
    return transaction


def reverse_restoration_transaction(
    db: Session,
    *,
    company_id: UUID,
    reversal_voucher_id: UUID,
    original_restoration_tx_id: UUID,
    voucher_item_line_id: UUID | None = None,
) -> InventoryTransaction:
    _company_and_voucher(db, company_id, reversal_voucher_id)
    original = db.scalar(
        select(InventoryTransaction)
        .where(
            InventoryTransaction.id == original_restoration_tx_id,
            InventoryTransaction.company_id == company_id,
            InventoryTransaction.direction == StockDirection.IN,
            InventoryTransaction.reverses_transaction_id.is_not(None),
        )
        .with_for_update()
    )
    if original is None:
        raise NotFoundError("Original stock restoration transaction not found")

    allocations = list(
        db.execute(
            select(FifoRestoration, FifoConsumption, StockLayer)
            .join(
                FifoConsumption,
                FifoConsumption.id == FifoRestoration.original_consumption_id,
            )
            .join(StockLayer, StockLayer.id == FifoConsumption.stock_layer_id)
            .where(FifoRestoration.restoration_transaction_id == original.id)
            .order_by(
                StockLayer.received_date.desc(),
                StockLayer.created_at.desc(),
                StockLayer.id.desc(),
            )
            .with_for_update()
        )
    )
    if not allocations:
        raise BusinessRuleError("Original restoration has no FIFO allocation trace")

    already_reversed = db.scalar(
        select(func.coalesce(func.sum(InventoryTransaction.quantity), 0)).where(
            InventoryTransaction.company_id == company_id,
            InventoryTransaction.reverses_transaction_id == original.id,
            InventoryTransaction.direction == StockDirection.OUT,
        )
    )
    target_qty = original.quantity - already_reversed
    if target_qty <= 0:
        raise BusinessRuleError("This stock restoration has already been reversed")

    plan: list[tuple[FifoConsumption, StockLayer, Decimal]] = []
    remaining = target_qty
    total_cost = Decimal("0")
    for restoration, consumption, layer in allocations:
        if remaining == 0:
            break
        take = min(remaining, restoration.quantity_restored)
        if layer.remaining_qty < take:
            raise StockLayerLockedOrConsumedError(
                "Cannot reverse stock return: restored stock has already been consumed"
            )
        plan.append((consumption, layer, take))
        total_cost += take * restoration.unit_cost
        remaining -= take
    if remaining != 0:
        raise BusinessRuleError("Restoration reversal allocation is inconsistent")

    if voucher_item_line_id is not None:
        _validate_voucher_item_line(
            db, company_id, reversal_voucher_id, original.item_id, voucher_item_line_id
        )
    total_cost = _money(total_cost)
    transaction = InventoryTransaction(
        company_id=company_id,
        voucher_id=reversal_voucher_id,
        item_id=original.item_id,
        warehouse_id=original.warehouse_id,
        direction=StockDirection.OUT,
        voucher_item_line_id=voucher_item_line_id,
        quantity=target_qty,
        rate=_money(total_cost / target_qty),
        total_value=total_cost,
        reverses_transaction_id=original.id,
    )
    db.add(transaction)
    db.flush()
    for consumption, layer, take in plan:
        layer.remaining_qty -= take
        db.add(
            FifoConsumption(
                inventory_transaction_id=transaction.id,
                stock_layer_id=layer.id,
                quantity_consumed=take,
                unit_cost=consumption.unit_cost,
            )
        )
    db.flush()
    return transaction


def get_item_fifo_valuation(
    db: Session,
    *,
    company_id: UUID,
    item_id: UUID | None = None,
    warehouse_id: UUID | None = None,
) -> list[dict]:
    warehouse_id = resolve_warehouse_id(db, company_id, warehouse_id)
    query = (
        select(
            StockItem.id.label("item_id"),
            StockItem.name.label("item_name"),
            StockItem.sku.label("sku"),
            func.coalesce(func.sum(StockLayer.remaining_qty), 0).label("quantity"),
            cast(
                func.coalesce(
                    func.sum(StockLayer.remaining_qty * StockLayer.unit_cost), 0
                ),
                Numeric(18, 4),
            ).label("valuation"),
        )
        .join(
            StockLayer,
            (StockLayer.item_id == StockItem.id)
            & (StockLayer.company_id == company_id)
            & (StockLayer.warehouse_id == warehouse_id)
            & (StockLayer.remaining_qty > 0),
        )
        .where(StockItem.company_id == company_id)
        .group_by(StockItem.id)
        .order_by(StockItem.name)
    )
    if item_id is not None:
        query = query.where(StockItem.id == item_id)
    return [
        {
            "item_id": row.item_id,
            "item_name": row.item_name,
            "sku": row.sku,
            "quantity": row.quantity,
            "valuation": row.valuation,
        }
        for row in db.execute(query)
    ]


def list_warehouses(db: Session, company_id: UUID) -> list[Warehouse]:
    return list(
        db.scalars(
            select(Warehouse)
            .where(Warehouse.company_id == company_id)
            .order_by(
                Warehouse.is_default.desc(),
                Warehouse.is_active.desc(),
                Warehouse.name,
            )
        )
    )


def create_warehouse(
    db: Session,
    company_id: UUID,
    payload: WarehouseCreate,
) -> Warehouse:
    company = db.scalar(
        select(Company)
        .where(Company.id == company_id, Company.is_active.is_(True))
        .with_for_update()
    )
    if company is None:
        raise NotFoundError("Active company not found")
    values = payload.model_dump()
    _ensure_warehouse_name_and_code_available(db, company_id, values)
    warehouse = Warehouse(
        company_id=company_id,
        is_default=False,
        is_active=True,
        **values,
    )
    db.add(warehouse)
    _save_warehouse(db)
    db.refresh(warehouse)
    return warehouse


def update_warehouse(
    db: Session,
    company_id: UUID,
    warehouse_id: UUID,
    payload: WarehouseUpdate,
) -> Warehouse:
    company = db.scalar(
        select(Company)
        .where(Company.id == company_id, Company.is_active.is_(True))
        .with_for_update()
    )
    if company is None:
        raise NotFoundError("Active company not found")
    warehouse = db.scalar(
        select(Warehouse)
        .where(
            Warehouse.id == warehouse_id,
            Warehouse.company_id == company_id,
        )
        .with_for_update()
    )
    if warehouse is None:
        raise NotFoundError("Warehouse not found")

    changes = payload.model_dump(exclude_unset=True)
    for field in ("name", "code", "is_default", "is_active"):
        if field in changes and changes[field] is None:
            raise BusinessRuleError(f"{field} cannot be null")
    _ensure_warehouse_name_and_code_available(
        db, company_id, changes, exclude_id=warehouse.id
    )
    next_is_default = changes.get("is_default", warehouse.is_default)
    next_is_active = changes.get("is_active", warehouse.is_active)
    if next_is_default and not next_is_active:
        raise BusinessRuleError("An inactive warehouse cannot be the default")
    if warehouse.is_default and not next_is_default:
        raise BusinessRuleError("Set another warehouse as default before unsetting this one")
    if warehouse.is_default and not next_is_active:
        raise BusinessRuleError("Set another warehouse as default before deactivating this one")
    if next_is_default:
        db.execute(
            update(Warehouse)
            .where(
                Warehouse.company_id == company_id,
                Warehouse.id != warehouse.id,
                Warehouse.is_default.is_(True),
            )
            .values(is_default=False)
        )
    for field, value in changes.items():
        setattr(warehouse, field, value)
    _save_warehouse(db)
    db.refresh(warehouse)
    return warehouse


def _ensure_warehouse_name_and_code_available(
    db: Session,
    company_id: UUID,
    values: dict,
    *,
    exclude_id: UUID | None = None,
) -> None:
    for field, detail in (
        ("name", "Warehouse name already exists in this company"),
        ("code", "Warehouse code already exists in this company"),
    ):
        value = values.get(field)
        if value is None:
            continue
        query = select(Warehouse.id).where(
            Warehouse.company_id == company_id,
            func.lower(getattr(Warehouse, field)) == value.lower(),
        )
        if exclude_id is not None:
            query = query.where(Warehouse.id != exclude_id)
        if db.scalar(query) is not None:
            raise ConflictError(detail)


def _save_warehouse(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        constraint_name = getattr(
            getattr(error.orig, "diag", None), "constraint_name", ""
        )
        if constraint_name in {
            "uq_warehouse_company_code",
            "uq_warehouse_company_name",
        }:
            raise ConflictError("Warehouse name or code already exists in this company") from error
        raise


def transfer_stock(
    db: Session,
    *,
    company_id: UUID,
    user_id: UUID,
    payload: StockTransferCreate,
) -> dict:
    try:
        company = db.scalar(
            select(Company)
            .where(Company.id == company_id, Company.is_active.is_(True))
            .with_for_update()
        )
        if company is None:
            raise NotFoundError("Active company not found")
        if not company.fy_start <= payload.transfer_date <= company.fy_end:
            raise BusinessRuleError("Transfer date is outside the company's financial year")
        if payload.source_warehouse_id == payload.destination_warehouse_id:
            raise BusinessRuleError("Source and destination warehouses must differ")

        source_warehouse_id = resolve_warehouse_id(
            db, company_id, payload.source_warehouse_id
        )
        destination_warehouse_id = resolve_warehouse_id(
            db, company_id, payload.destination_warehouse_id
        )
        voucher = Voucher(
            company_id=company_id,
            voucher_type=VoucherType.STOCK_TRANSFER,
            voucher_number=_next_transfer_number(db, company_id),
            voucher_date=payload.transfer_date,
            narration=payload.narration or "Inter-warehouse stock transfer",
            total_amount=ZERO,
            created_by=user_id,
        )
        db.add(voucher)
        db.flush()
        source_transaction, total_value = record_stock_out(
            db,
            company_id=company_id,
            voucher_id=voucher.id,
            item_id=payload.item_id,
            warehouse_id=source_warehouse_id,
            movement_date=payload.transfer_date,
            quantity=payload.quantity,
        )
        cost_slices = list(
            db.execute(
                select(FifoConsumption, StockLayer)
                .join(StockLayer, StockLayer.id == FifoConsumption.stock_layer_id)
                .where(
                    FifoConsumption.inventory_transaction_id == source_transaction.id
                )
                .order_by(
                    StockLayer.received_date,
                    StockLayer.created_at,
                    StockLayer.id,
                )
            )
        )
        for consumption, _source_layer in cost_slices:
            record_stock_in(
                db,
                company_id=company_id,
                voucher_id=voucher.id,
                item_id=payload.item_id,
                warehouse_id=destination_warehouse_id,
                received_date=payload.transfer_date,
                quantity=consumption.quantity_consumed,
                unit_cost=consumption.unit_cost,
            )
        if sum(
            (consumption.quantity_consumed for consumption, _layer in cost_slices),
            ZERO,
        ) != payload.quantity:
            raise RuntimeError("FIFO transfer allocations do not match requested quantity")

        db.add(
            AuditLog(
                company_id=company_id,
                user_id=user_id,
                action="stock.transferred",
                entity_type="voucher",
                entity_id=voucher.id,
                details={
                    "item_id": str(payload.item_id),
                    "source_warehouse_id": str(source_warehouse_id),
                    "destination_warehouse_id": str(destination_warehouse_id),
                    "quantity": str(payload.quantity),
                    "total_value": str(total_value),
                },
            )
        )
        db.commit()
        return {
            "voucher_id": voucher.id,
            "voucher_number": voucher.voucher_number,
            "voucher_date": voucher.voucher_date,
            "item_id": payload.item_id,
            "source_warehouse_id": source_warehouse_id,
            "destination_warehouse_id": destination_warehouse_id,
            "quantity": payload.quantity,
            "total_value": total_value,
        }
    except IntegrityError as error:
        db.rollback()
        constraint_name = getattr(
            getattr(error.orig, "diag", None), "constraint_name", ""
        )
        if constraint_name == "uq_voucher_company_type_number":
            raise ConflictError("Transfer voucher number already exists") from error
        raise
    except Exception:
        db.rollback()
        raise


def _next_transfer_number(db: Session, company_id: UUID) -> str:
    numbers = db.scalars(
        select(Voucher.voucher_number).where(
            Voucher.company_id == company_id,
            Voucher.voucher_type == VoucherType.STOCK_TRANSFER,
        )
    )
    highest = 0
    for number in numbers:
        if number.startswith("TRF-") and number[4:].isdigit():
            highest = max(highest, int(number[4:]))
    return f"TRF-{highest + 1:04d}"
