from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import Numeric, cast, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import (
    BusinessRuleError,
    InsufficientStockError,
    NotFoundError,
    StockLayerLockedOrConsumedError,
)
from app.models.accounting import Ledger
from app.models.company import Company
from app.models.inventory import (
    FifoConsumption,
    FifoRestoration,
    InventoryTransaction,
    StockDirection,
    StockItem,
    StockLayer,
)
from app.models.voucher import Voucher, VoucherItemLine


FOUR_PLACES = Decimal("0.0001")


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
    company = db.get(Company, company_id)
    if company is None or not company.is_active:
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


def record_stock_in(
    db: Session,
    *,
    company_id: UUID,
    voucher_id: UUID,
    item_id: UUID,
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
    _stock_item(db, company_id, item_id, require_active=True)
    if voucher_item_line_id is not None:
        _validate_voucher_item_line(
            db, company_id, voucher_id, item_id, voucher_item_line_id
        )

    transaction = InventoryTransaction(
        company_id=company_id,
        voucher_id=voucher_id,
        item_id=item_id,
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
    db: Session, *, company_id: UUID, item_id: UUID | None = None
) -> list[dict]:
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
