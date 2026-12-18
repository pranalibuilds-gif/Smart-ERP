from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models.accounting import AccountGroup, AccountNature, Ledger
from app.models.company import Company
from app.models.inventory import StockGroup, StockItem, StockLayer, Unit
from app.models.voucher import VoucherEntry, VoucherItemLine
from app.schemas.masters import (
    AccountGroupCreate,
    LedgerCreate,
    LedgerUpdate,
    StockGroupCreate,
    StockItemCreate,
    StockItemUpdate,
    UnitCreate,
)
from app.services.inventory_service import resolve_warehouse_id


def _raise_on_unique_conflict(error: IntegrityError) -> None:
    constraint_name = getattr(getattr(error.orig, "diag", None), "constraint_name", "")
    if constraint_name and constraint_name.startswith("uq_"):
        raise ConflictError("A master with that name or SKU already exists in this company") from error
    raise error


def _check_name_available(
    db: Session,
    model: type,
    company_id: UUID,
    name: str,
    *,
    exclude_id: UUID | None = None,
    field: str = "name",
) -> None:
    column = getattr(model, field)
    query = select(model.id).where(
        model.company_id == company_id,
        func.lower(column) == name.strip().lower(),
    )
    if exclude_id is not None:
        query = query.where(model.id != exclude_id)
    if db.scalar(query) is not None:
        raise ConflictError(f"{field.replace('_', ' ').capitalize()} already exists in this company")


def _get_company_row(
    db: Session, model: type, entity_id: UUID, company_id: UUID, label: str
):
    row = db.scalar(
        select(model).where(model.id == entity_id, model.company_id == company_id)
    )
    if row is None:
        raise NotFoundError(f"{label} not found")
    return row


def _save(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        _raise_on_unique_conflict(error)


def list_groups(
    db: Session, company_id: UUID, search: str | None = None
) -> list[AccountGroup]:
    query = select(AccountGroup).where(AccountGroup.company_id == company_id)
    if search:
        query = query.where(AccountGroup.name.ilike(f"%{search.strip()}%"))
    return list(db.scalars(query.order_by(AccountGroup.name)))


def create_group(
    db: Session, company_id: UUID, payload: AccountGroupCreate
) -> AccountGroup:
    _check_name_available(db, AccountGroup, company_id, payload.name)
    if payload.parent_id is not None:
        parent = db.scalar(
            select(AccountGroup).where(
                AccountGroup.id == payload.parent_id,
                AccountGroup.company_id == company_id,
            )
        )
        if parent is None:
            raise NotFoundError("Parent account group not found")
        if parent.nature != payload.nature:
            raise BusinessRuleError("Account group nature must match its parent")

    group = AccountGroup(company_id=company_id, **payload.model_dump())
    db.add(group)
    _save(db)
    db.refresh(group)
    return group


def _ledger_response(db: Session, ledger: Ledger) -> dict:
    group = db.get(AccountGroup, ledger.group_id)
    if group is None:
        raise NotFoundError("Ledger account group not found")
    return {
        "id": ledger.id,
        "company_id": ledger.company_id,
        "group_id": ledger.group_id,
        "group_name": group.name,
        "nature": group.nature,
        "name": ledger.name,
        "opening_balance": ledger.opening_balance,
        "opening_balance_type": ledger.opening_balance_type,
        "gst_or_tax_id": ledger.gst_or_tax_id,
        "state_code": ledger.state_code,
        "mobile": ledger.mobile,
        "address": ledger.address,
        "is_active": ledger.is_active,
    }


def list_ledgers(
    db: Session,
    company_id: UUID,
    search: str | None = None,
    group_id: UUID | None = None,
    include_inactive: bool = False,
) -> list[dict]:
    query = (
        select(Ledger, AccountGroup.name, AccountGroup.nature)
        .join(AccountGroup, AccountGroup.id == Ledger.group_id)
        .where(Ledger.company_id == company_id)
    )
    if not include_inactive:
        query = query.where(Ledger.is_active.is_(True))
    if search:
        query = query.where(Ledger.name.ilike(f"%{search.strip()}%"))
    if group_id is not None:
        query = query.where(Ledger.group_id == group_id)
    return [
        {
            "id": ledger.id,
            "company_id": ledger.company_id,
            "group_id": ledger.group_id,
            "group_name": group_name,
            "nature": nature,
            "name": ledger.name,
            "opening_balance": ledger.opening_balance,
            "opening_balance_type": ledger.opening_balance_type,
            "gst_or_tax_id": ledger.gst_or_tax_id,
            "state_code": ledger.state_code,
            "mobile": ledger.mobile,
            "address": ledger.address,
            "is_active": ledger.is_active,
        }
        for ledger, group_name, nature in db.execute(query.order_by(Ledger.name))
    ]


def create_ledger(
    db: Session, company_id: UUID, payload: LedgerCreate
) -> dict:
    _check_name_available(db, Ledger, company_id, payload.name)
    group = db.scalar(
        select(AccountGroup).where(
            AccountGroup.id == payload.group_id,
            AccountGroup.company_id == company_id,
        )
    )
    if group is None:
        raise NotFoundError("Account group not found")
    ledger = Ledger(company_id=company_id, **payload.model_dump())
    db.add(ledger)
    _save(db)
    db.refresh(ledger)
    return _ledger_response(db, ledger)


def get_ledger(db: Session, company_id: UUID, ledger_id: UUID) -> dict:
    ledger = _get_company_row(db, Ledger, ledger_id, company_id, "Ledger")
    return _ledger_response(db, ledger)


def update_ledger(
    db: Session, company_id: UUID, ledger_id: UUID, payload: LedgerUpdate
) -> dict:
    ledger = _get_company_row(db, Ledger, ledger_id, company_id, "Ledger")
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is not None:
        _check_name_available(
            db, Ledger, company_id, changes["name"], exclude_id=ledger.id
        )
    for field, value in changes.items():
        setattr(ledger, field, value)
    _save(db)
    db.refresh(ledger)
    return _ledger_response(db, ledger)


def deactivate_ledger(db: Session, company_id: UUID, ledger_id: UUID) -> None:
    ledger = _get_company_row(db, Ledger, ledger_id, company_id, "Ledger")
    has_entries = db.scalar(
        select(VoucherEntry.id).where(VoucherEntry.ledger_id == ledger.id).limit(1)
    )
    if has_entries is not None or ledger.opening_balance != Decimal("0"):
        raise ConflictError("Ledger with an opening balance or posted entries cannot be deactivated")
    ledger.is_active = False
    _save(db)


def list_units(
    db: Session, company_id: UUID, search: str | None = None
) -> list[Unit]:
    query = select(Unit).where(Unit.company_id == company_id)
    if search:
        term = f"%{search.strip()}%"
        query = query.where((Unit.name.ilike(term)) | (Unit.symbol.ilike(term)))
    return list(db.scalars(query.order_by(Unit.name)))


def create_unit(db: Session, company_id: UUID, payload: UnitCreate) -> Unit:
    _check_name_available(db, Unit, company_id, payload.name)
    unit = Unit(company_id=company_id, **payload.model_dump())
    db.add(unit)
    _save(db)
    db.refresh(unit)
    return unit


def list_stock_groups(
    db: Session, company_id: UUID, search: str | None = None
) -> list[StockGroup]:
    query = select(StockGroup).where(StockGroup.company_id == company_id)
    if search:
        query = query.where(StockGroup.name.ilike(f"%{search.strip()}%"))
    return list(db.scalars(query.order_by(StockGroup.name)))


def create_stock_group(
    db: Session, company_id: UUID, payload: StockGroupCreate
) -> StockGroup:
    _check_name_available(db, StockGroup, company_id, payload.name)
    group = StockGroup(company_id=company_id, **payload.model_dump())
    db.add(group)
    _save(db)
    db.refresh(group)
    return group


def _stock_item_rows(
    db: Session,
    company_id: UUID,
    *,
    item_id: UUID | None = None,
    search: str | None = None,
    stock_group_id: UUID | None = None,
    include_inactive: bool = False,
) -> list[tuple[StockItem, Decimal]]:
    query = (
        select(StockItem, func.coalesce(func.sum(StockLayer.remaining_qty), 0))
        .outerjoin(
            StockLayer,
            (StockLayer.item_id == StockItem.id)
            & (StockLayer.company_id == company_id),
        )
        .where(StockItem.company_id == company_id)
        .group_by(StockItem.id)
    )
    if item_id is not None:
        query = query.where(StockItem.id == item_id)
    if not include_inactive:
        query = query.where(StockItem.is_active.is_(True))
    if search:
        term = f"%{search.strip()}%"
        query = query.where(
            StockItem.name.ilike(term) | StockItem.sku.ilike(term)
        )
    if stock_group_id is not None:
        query = query.where(StockItem.stock_group_id == stock_group_id)
    return list(db.execute(query.order_by(StockItem.name)))


def _stock_item_response(item: StockItem, current_stock: Decimal) -> dict:
    return {
        "id": item.id,
        "company_id": item.company_id,
        "stock_group_id": item.stock_group_id,
        "unit_id": item.unit_id,
        "name": item.name,
        "sku": item.sku,
        "hsn_code": item.hsn_code,
        "purchase_price": item.purchase_price,
        "selling_price": item.selling_price,
        "tax_percent": item.tax_percent,
        "reorder_level": item.reorder_level,
        "is_active": item.is_active,
        "current_stock": current_stock,
    }


def list_stock_items(
    db: Session,
    company_id: UUID,
    search: str | None = None,
    stock_group_id: UUID | None = None,
    include_inactive: bool = False,
) -> list[dict]:
    return [
        _stock_item_response(item, current_stock)
        for item, current_stock in _stock_item_rows(
            db,
            company_id,
            search=search,
            stock_group_id=stock_group_id,
            include_inactive=include_inactive,
        )
    ]


def _validate_item_references(
    db: Session, company_id: UUID, unit_id: UUID, stock_group_id: UUID | None
) -> None:
    if db.scalar(
        select(Unit.id).where(Unit.id == unit_id, Unit.company_id == company_id)
    ) is None:
        raise NotFoundError("Unit not found")
    if stock_group_id is not None and db.scalar(
        select(StockGroup.id).where(
            StockGroup.id == stock_group_id,
            StockGroup.company_id == company_id,
        )
    ) is None:
        raise NotFoundError("Stock group not found")


def create_stock_item(
    db: Session, company: Company, payload: StockItemCreate
) -> dict:
    _check_name_available(
        db, StockItem, company.id, payload.sku, field="sku"
    )
    _validate_item_references(
        db, company.id, payload.unit_id, payload.stock_group_id
    )
    item_values = payload.model_dump(
        exclude={"opening_quantity", "opening_rate"}
    )
    item = StockItem(company_id=company.id, **item_values)
    db.add(item)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        _raise_on_unique_conflict(error)
    if payload.opening_quantity > 0:
        db.add(
            StockLayer(
                company_id=company.id,
                item_id=item.id,
                warehouse_id=resolve_warehouse_id(db, company.id),
                source_voucher_id=None,
                received_date=company.fy_start,
                initial_qty=payload.opening_quantity,
                remaining_qty=payload.opening_quantity,
                unit_cost=payload.opening_rate,
            )
        )
    _save(db)
    db.refresh(item)
    return _stock_item_response(item, payload.opening_quantity)


def get_stock_item(
    db: Session, company_id: UUID, item_id: UUID
) -> dict:
    rows = _stock_item_rows(db, company_id, item_id=item_id, include_inactive=True)
    if not rows:
        raise NotFoundError("Stock item not found")
    item, current_stock = rows[0]
    return _stock_item_response(item, current_stock)


def update_stock_item(
    db: Session,
    company_id: UUID,
    item_id: UUID,
    payload: StockItemUpdate,
) -> dict:
    item = _get_company_row(db, StockItem, item_id, company_id, "Stock item")
    changes = payload.model_dump(exclude_unset=True)
    unit_id = changes.get("unit_id", item.unit_id)
    stock_group_id = changes.get("stock_group_id", item.stock_group_id)
    _validate_item_references(db, company_id, unit_id, stock_group_id)
    for field, value in changes.items():
        setattr(item, field, value)
    _save(db)
    db.refresh(item)
    return get_stock_item(db, company_id, item_id)


def deactivate_stock_item(db: Session, company_id: UUID, item_id: UUID) -> None:
    item = _get_company_row(db, StockItem, item_id, company_id, "Stock item")
    current_stock = db.scalar(
        select(func.coalesce(func.sum(StockLayer.remaining_qty), 0)).where(
            StockLayer.item_id == item.id,
            StockLayer.company_id == company_id,
        )
    )
    has_lines = db.scalar(
        select(VoucherItemLine.id)
        .where(VoucherItemLine.item_id == item.id)
        .limit(1)
    )
    if current_stock and current_stock > 0:
        raise ConflictError("Stock item with remaining inventory cannot be deactivated")
    if has_lines is not None:
        raise ConflictError("Stock item with posted voucher lines cannot be deactivated")
    item.is_active = False
    _save(db)
