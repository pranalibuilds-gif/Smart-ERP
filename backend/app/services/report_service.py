from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import TypedDict
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.accounting import AccountGroup, AccountNature, BalanceType, Ledger
from app.models.company import Company
from app.models.inventory import (
    FifoConsumption,
    FifoRestoration,
    InventoryTransaction,
    StockDirection,
    StockItem,
    StockLayer,
    Unit,
    Warehouse,
)
from app.models.voucher import (
    SupplyType,
    Voucher,
    VoucherEntry,
    VoucherItemLine,
    VoucherType,
)
from app.schemas.reports import (
    BalanceSheetGroup,
    BalanceSheetResponse,
    FinancialGroupRow,
    LedgerStatementResponse,
    ProfitAndLossResponse,
    StatementLine,
    StockSummaryResponse,
    StockSummaryRow,
    TrialBalanceResponse,
    TrialBalanceRow,
    GstHeadSummary,
    GstRegisterResponse,
    GstRegisterRow,
    GstRegisterTotals,
    GstSummaryResponse,
)


FOUR_PLACES = Decimal("0.0001")
ZERO = Decimal("0")


class _LedgerBalance(TypedDict):
    ledger_id: UUID
    ledger_name: str
    group_id: UUID
    group_name: str
    nature: AccountNature
    signed: Decimal


def _money(value: Decimal | None) -> Decimal:
    return (value or ZERO).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)


def _signed_balance(amount: Decimal, balance_type: BalanceType) -> Decimal:
    return amount if balance_type == BalanceType.DR else -amount


def _balance_parts(signed: Decimal) -> tuple[Decimal, BalanceType]:
    if signed < 0:
        return -signed, BalanceType.CR
    return signed, BalanceType.DR


def _as_of_date(company: Company, requested: date | None) -> date:
    if requested is None:
        return company.fy_end
    return min(max(requested, company.fy_start), company.fy_end)


def _activity_subquery(
    company: Company, date_from: date, date_to: date
):
    return (
        select(
            VoucherEntry.ledger_id.label("ledger_id"),
            func.sum(VoucherEntry.debit_amount).label("debit"),
            func.sum(VoucherEntry.credit_amount).label("credit"),
        )
        .join(Voucher, Voucher.id == VoucherEntry.voucher_id)
        .where(
            Voucher.company_id == company.id,
            Voucher.voucher_date >= date_from,
            Voucher.voucher_date <= date_to,
        )
        .group_by(VoucherEntry.ledger_id)
        .subquery()
    )


def _ledger_balances(
    db: Session, company: Company, as_of: date
) -> list[_LedgerBalance]:
    activity = _activity_subquery(company, company.fy_start, as_of)
    rows = db.execute(
        select(
            Ledger.id,
            Ledger.name,
            AccountGroup.id,
            AccountGroup.name,
            AccountGroup.nature,
            Ledger.opening_balance,
            Ledger.opening_balance_type,
            func.coalesce(activity.c.debit, ZERO),
            func.coalesce(activity.c.credit, ZERO),
        )
        .join(AccountGroup, AccountGroup.id == Ledger.group_id)
        .outerjoin(activity, activity.c.ledger_id == Ledger.id)
        .where(Ledger.company_id == company.id)
        .order_by(AccountGroup.name, Ledger.name)
    )
    result: list[_LedgerBalance] = []
    for (
        ledger_id,
        ledger_name,
        group_id,
        group_name,
        nature,
        opening_balance,
        opening_type,
        debit,
        credit,
    ) in rows:
        signed = (
            _signed_balance(opening_balance, opening_type)
            + _money(debit)
            - _money(credit)
        )
        result.append(
            {
                "ledger_id": ledger_id,
                "ledger_name": ledger_name,
                "group_id": group_id,
                "group_name": group_name,
                "nature": nature,
                "signed": _money(signed),
            }
        )
    return result


def _opening_stock_by_item(
    db: Session,
    company: Company,
    as_of: date,
    warehouse_id: UUID | None = None,
) -> dict[UUID, tuple[Decimal, Decimal]]:
    query = (
        select(
            StockLayer.item_id,
            func.sum(StockLayer.initial_qty),
            func.sum(StockLayer.initial_qty * StockLayer.unit_cost),
        )
        .where(
            StockLayer.company_id == company.id,
            StockLayer.source_voucher_id.is_(None),
            StockLayer.received_date <= as_of,
        )
        .group_by(StockLayer.item_id)
    )
    if warehouse_id is not None:
        query = query.where(StockLayer.warehouse_id == warehouse_id)
    rows = db.execute(query)
    return {
        item_id: (_money(quantity), _money(value))
        for item_id, quantity, value in rows
    }


def _stock_closing_by_item(
    db: Session,
    company: Company,
    as_of: date,
    warehouse_id: UUID | None = None,
) -> dict[UUID, tuple[Decimal, Decimal]]:
    consumed = (
        select(
            FifoConsumption.stock_layer_id.label("layer_id"),
            func.sum(FifoConsumption.quantity_consumed).label("quantity"),
        )
        .join(
            InventoryTransaction,
            InventoryTransaction.id == FifoConsumption.inventory_transaction_id,
        )
        .join(Voucher, Voucher.id == InventoryTransaction.voucher_id)
        .where(
            InventoryTransaction.company_id == company.id,
            Voucher.company_id == company.id,
            Voucher.voucher_date <= as_of,
        )
        .group_by(FifoConsumption.stock_layer_id)
        .subquery()
    )
    restoration_transaction = aliased(InventoryTransaction)
    restoration_voucher = aliased(Voucher)
    restored = (
        select(
            FifoConsumption.stock_layer_id.label("layer_id"),
            func.sum(FifoRestoration.quantity_restored).label("quantity"),
        )
        .join(
            FifoConsumption,
            FifoConsumption.id == FifoRestoration.original_consumption_id,
        )
        .join(
            restoration_transaction,
            restoration_transaction.id
            == FifoRestoration.restoration_transaction_id,
        )
        .join(
            restoration_voucher,
            restoration_voucher.id == restoration_transaction.voucher_id,
        )
        .where(
            restoration_transaction.company_id == company.id,
            restoration_voucher.company_id == company.id,
            restoration_voucher.voucher_date <= as_of,
        )
        .group_by(FifoConsumption.stock_layer_id)
        .subquery()
    )
    remaining = (
        StockLayer.initial_qty
        - func.coalesce(consumed.c.quantity, ZERO)
        + func.coalesce(restored.c.quantity, ZERO)
    )
    query = (
        select(
            StockLayer.item_id,
            func.sum(remaining),
            func.sum(remaining * StockLayer.unit_cost),
        )
        .outerjoin(consumed, consumed.c.layer_id == StockLayer.id)
        .outerjoin(restored, restored.c.layer_id == StockLayer.id)
        .where(
            StockLayer.company_id == company.id,
            StockLayer.received_date <= as_of,
        )
        .group_by(StockLayer.item_id)
    )
    if warehouse_id is not None:
        query = query.where(StockLayer.warehouse_id == warehouse_id)
    rows = db.execute(query)
    return {
        item_id: (_money(quantity), _money(value))
        for item_id, quantity, value in rows
    }


def _stock_total_value(db: Session, company: Company, as_of: date) -> Decimal:
    values = _stock_closing_by_item(db, company, as_of)
    return _money(sum((value for _quantity, value in values.values()), ZERO))


def get_trial_balance(
    db: Session, company: Company, as_of_date: date | None = None
) -> TrialBalanceResponse:
    as_of = _as_of_date(company, as_of_date)
    balances = _ledger_balances(db, company, as_of)
    rows = []
    for balance in balances:
        signed = balance["signed"]
        if signed == ZERO:
            continue
        amount, balance_type = _balance_parts(signed)
        rows.append(
            TrialBalanceRow(
                ledger_id=balance["ledger_id"],
                ledger_name=balance["ledger_name"],
                group_name=balance["group_name"],
                nature=balance["nature"],
                debit=amount if balance_type == BalanceType.DR else ZERO,
                credit=amount if balance_type == BalanceType.CR else ZERO,
            )
        )

    opening_stock = _money(
        sum(
            (
                value
                for _quantity, value in _opening_stock_by_item(
                    db, company, as_of
                ).values()
            ),
            ZERO,
        )
    )
    if opening_stock:
        rows.append(
            TrialBalanceRow(
                ledger_id=None,
                ledger_name="Opening Stock",
                group_name="Stock-in-Hand",
                nature=AccountNature.ASSET,
                debit=opening_stock,
                credit=ZERO,
            )
        )

    rows.sort(key=lambda row: (row.group_name.casefold(), row.ledger_name.casefold()))
    total_debit = _money(sum((row.debit for row in rows), ZERO))
    total_credit = _money(sum((row.credit for row in rows), ZERO))
    return TrialBalanceResponse(
        as_of_date=as_of,
        rows=rows,
        total_debit=total_debit,
        total_credit=total_credit,
        is_balanced=total_debit == total_credit,
    )


def _period_group_totals(
    db: Session, company: Company, as_of: date
) -> tuple[list[FinancialGroupRow], list[FinancialGroupRow], Decimal, Decimal]:
    activity = _activity_subquery(company, company.fy_start, as_of)
    rows = db.execute(
        select(
            AccountGroup.id,
            AccountGroup.name,
            AccountGroup.nature,
            func.coalesce(func.sum(activity.c.debit), ZERO),
            func.coalesce(func.sum(activity.c.credit), ZERO),
        )
        .join(Ledger, Ledger.group_id == AccountGroup.id)
        .outerjoin(activity, activity.c.ledger_id == Ledger.id)
        .where(AccountGroup.company_id == company.id)
        .group_by(AccountGroup.id, AccountGroup.name, AccountGroup.nature)
        .order_by(AccountGroup.name)
    )
    income_groups = []
    expense_groups = []
    for group_id, group_name, nature, debit, credit in rows:
        if nature == AccountNature.INCOME:
            amount = _money(credit - debit)
            if amount:
                income_groups.append(
                    FinancialGroupRow(
                        group_id=group_id, group_name=group_name, amount=amount
                    )
                )
        elif nature == AccountNature.EXPENSE:
            amount = _money(debit - credit)
            if amount:
                expense_groups.append(
                    FinancialGroupRow(
                        group_id=group_id, group_name=group_name, amount=amount
                    )
                )

    purchase_groups = (
        select(AccountGroup.id.label("id"))
        .where(
            AccountGroup.company_id == company.id,
            AccountGroup.name == "Purchase Accounts",
        )
        .cte("purchase_groups", recursive=True)
    )
    purchase_groups = purchase_groups.union_all(
        select(AccountGroup.id).where(
            AccountGroup.company_id == company.id,
            AccountGroup.parent_id == purchase_groups.c.id,
        )
    )
    purchase_group_ids = set(db.scalars(select(purchase_groups.c.id)))
    purchase_total = _money(
        sum(
            (
                row.amount
                for row in expense_groups
                if row.group_id in purchase_group_ids
            ),
            ZERO,
        )
    )
    income_total = _money(sum((row.amount for row in income_groups), ZERO))
    return income_groups, expense_groups, income_total, purchase_total


def get_profit_and_loss(
    db: Session, company: Company, as_of_date: date | None = None
) -> ProfitAndLossResponse:
    as_of = _as_of_date(company, as_of_date)
    opening_stock = _money(
        sum(
            (
                value
                for _quantity, value in _opening_stock_by_item(
                    db, company, as_of
                ).values()
            ),
            ZERO,
        )
    )
    closing_stock = _stock_total_value(db, company, as_of)
    income_groups, expense_groups, income_total, purchase_total = (
        _period_group_totals(db, company, as_of)
    )
    expense_total = _money(sum((row.amount for row in expense_groups), ZERO))
    other_expenses = _money(expense_total - purchase_total)
    gross_profit = _money(
        income_total - (opening_stock + purchase_total - closing_stock)
    )
    total_income_side = _money(income_total + closing_stock)
    total_expense_side = _money(expense_total + opening_stock)
    net_result = _money(total_income_side - total_expense_side)
    return ProfitAndLossResponse(
        date_from=company.fy_start,
        as_of_date=as_of,
        opening_stock=opening_stock,
        closing_stock=closing_stock,
        income_groups=income_groups,
        expense_groups=expense_groups,
        purchase_total=purchase_total,
        other_expenses=other_expenses,
        gross_profit=gross_profit,
        total_income_side=total_income_side,
        total_expense_side=total_expense_side,
        net_profit=max(net_result, ZERO),
        net_loss=max(-net_result, ZERO),
    )


def get_balance_sheet(
    db: Session, company: Company, as_of_date: date | None = None
) -> BalanceSheetResponse:
    as_of = _as_of_date(company, as_of_date)
    balances = _ledger_balances(db, company, as_of)
    assets_by_group: dict[UUID, tuple[str, Decimal]] = {}
    liabilities_by_group: dict[UUID, tuple[str, Decimal]] = {}
    for balance in balances:
        signed = balance["signed"]
        nature = balance["nature"]
        group_id = balance["group_id"]
        group_name = balance["group_name"]
        if nature == AccountNature.ASSET:
            if signed > ZERO:
                prior = assets_by_group.get(group_id, (group_name, ZERO))[1]
                assets_by_group[group_id] = (group_name, prior + signed)
            elif signed < ZERO:
                prior = liabilities_by_group.get(group_id, (group_name, ZERO))[1]
                liabilities_by_group[group_id] = (group_name, prior - signed)
        elif nature == AccountNature.LIABILITY:
            if signed < ZERO:
                prior = liabilities_by_group.get(group_id, (group_name, ZERO))[1]
                liabilities_by_group[group_id] = (group_name, prior - signed)
            elif signed > ZERO:
                prior = assets_by_group.get(group_id, (group_name, ZERO))[1]
                assets_by_group[group_id] = (group_name, prior + signed)

    closing_stock = _stock_total_value(db, company, as_of)
    profit_and_loss = get_profit_and_loss(db, company, as_of)
    net_profit_or_loss = _money(
        profit_and_loss.net_profit - profit_and_loss.net_loss
    )
    assets = _money(
        sum((amount for _name, amount in assets_by_group.values()), ZERO)
        + closing_stock
        + max(-net_profit_or_loss, ZERO)
    )
    liabilities_before_difference = _money(
        sum((amount for _name, amount in liabilities_by_group.values()), ZERO)
        + max(net_profit_or_loss, ZERO)
    )
    opening_balance_difference = _money(assets - liabilities_before_difference)
    total_liabilities_and_equity = _money(
        liabilities_before_difference + opening_balance_difference
    )
    return BalanceSheetResponse(
        as_of_date=as_of,
        asset_groups=[
            BalanceSheetGroup(
                group_id=group_id,
                group_name=name,
                amount=_money(amount),
            )
            for group_id, (name, amount) in sorted(
                assets_by_group.items(), key=lambda row: row[1][0].casefold()
            )
            if amount
        ],
        closing_stock=closing_stock,
        liability_groups=[
            BalanceSheetGroup(
                group_id=group_id,
                group_name=name,
                amount=_money(amount),
            )
            for group_id, (name, amount) in sorted(
                liabilities_by_group.items(), key=lambda row: row[1][0].casefold()
            )
            if amount
        ],
        net_profit_or_loss=net_profit_or_loss,
        opening_balance_difference=opening_balance_difference,
        total_assets=assets,
        total_liabilities_and_equity=total_liabilities_and_equity,
        is_balanced=assets == total_liabilities_and_equity,
    )


def get_stock_summary(
    db: Session,
    company: Company,
    as_of_date: date | None = None,
    warehouse_id: UUID | None = None,
) -> StockSummaryResponse:
    as_of = _as_of_date(company, as_of_date)
    if warehouse_id is not None and db.scalar(
        select(Warehouse.id).where(
            Warehouse.id == warehouse_id,
            Warehouse.company_id == company.id,
            Warehouse.is_active.is_(True),
        )
    ) is None:
        raise NotFoundError("Active warehouse not found in this company")
    opening = _opening_stock_by_item(db, company, as_of, warehouse_id)
    closing = _stock_closing_by_item(db, company, as_of, warehouse_id)
    movement_query = (
        select(
            InventoryTransaction.item_id,
            InventoryTransaction.direction,
            func.sum(InventoryTransaction.quantity),
            func.sum(InventoryTransaction.total_value),
        )
        .join(Voucher, Voucher.id == InventoryTransaction.voucher_id)
        .where(
            InventoryTransaction.company_id == company.id,
            Voucher.company_id == company.id,
            Voucher.voucher_date >= company.fy_start,
            Voucher.voucher_date <= as_of,
        )
        .group_by(InventoryTransaction.item_id, InventoryTransaction.direction)
    )
    if warehouse_id is not None:
        movement_query = movement_query.where(
            InventoryTransaction.warehouse_id == warehouse_id
        )
    movements = db.execute(movement_query)
    movements_by_item: dict[
        UUID, dict[StockDirection, tuple[Decimal, Decimal]]
    ] = defaultdict(dict)
    for item_id, direction, quantity, value in movements:
        movements_by_item[item_id][direction] = (_money(quantity), _money(value))

    rows = []
    for item, unit_symbol in db.execute(
        select(StockItem, Unit.symbol)
        .join(Unit, Unit.id == StockItem.unit_id)
        .where(StockItem.company_id == company.id)
        .order_by(StockItem.name)
    ):
        opening_qty, opening_value = opening.get(item.id, (ZERO, ZERO))
        closing_qty, closing_value = closing.get(item.id, (ZERO, ZERO))
        inward_qty, inward_value = movements_by_item[item.id].get(
            StockDirection.IN, (ZERO, ZERO)
        )
        outward_qty, outward_value = movements_by_item[item.id].get(
            StockDirection.OUT, (ZERO, ZERO)
        )
        rows.append(
            StockSummaryRow(
                item_id=item.id,
                name=item.name,
                sku=item.sku,
                unit_symbol=unit_symbol,
                opening_qty=opening_qty,
                opening_value=opening_value,
                inward_qty=inward_qty,
                inward_value=inward_value,
                outward_qty=outward_qty,
                outward_value=outward_value,
                closing_qty=closing_qty,
                closing_value=closing_value,
                reorder_level=item.reorder_level,
                is_low_stock=(
                    item.reorder_level > ZERO and closing_qty <= item.reorder_level
                ),
            )
        )
    total_closing_value = _money(
        sum((row.closing_value for row in rows), ZERO)
    )
    return StockSummaryResponse(
        as_of_date=as_of,
        rows=rows,
        total_closing_value=total_closing_value,
    )


def get_ledger_statement(
    db: Session,
    company: Company,
    ledger_id: UUID,
    *,
    date_from: date | None = None,
    as_of_date: date | None = None,
) -> LedgerStatementResponse:
    as_of = _as_of_date(company, as_of_date)
    statement_from = _as_of_date(company, date_from or company.fy_start)
    if statement_from > as_of:
        raise BusinessRuleError("date_from must be on or before as_of_date")
    ledger = db.scalar(
        select(Ledger).where(
            Ledger.id == ledger_id,
            Ledger.company_id == company.id,
        )
    )
    if ledger is None:
        raise NotFoundError("Ledger not found")

    signed = _signed_balance(ledger.opening_balance, ledger.opening_balance_type)
    entries = []
    rows = db.execute(
        select(Voucher, VoucherEntry)
        .join(VoucherEntry, VoucherEntry.voucher_id == Voucher.id)
        .where(
            Voucher.company_id == company.id,
            VoucherEntry.ledger_id == ledger.id,
            Voucher.voucher_date >= company.fy_start,
            Voucher.voucher_date <= as_of,
        )
        .order_by(
            Voucher.voucher_date,
            Voucher.created_at,
            VoucherEntry.created_at,
            VoucherEntry.id,
        )
    )
    opening_signed = signed
    for voucher, entry in rows:
        signed += entry.debit_amount - entry.credit_amount
        signed = _money(signed)
        if voucher.voucher_date < statement_from:
            opening_signed = signed
            continue
        running_amount, running_type = _balance_parts(signed)
        entries.append(
            StatementLine(
                voucher_date=voucher.voucher_date,
                voucher_number=voucher.voucher_number,
                voucher_type=voucher.voucher_type,
                narration=voucher.narration,
                debit=entry.debit_amount,
                credit=entry.credit_amount,
                running_balance=running_amount,
                running_type=running_type,
            )
        )
    opening_amount, opening_type = _balance_parts(opening_signed)
    closing_amount, closing_type = _balance_parts(signed)
    return LedgerStatementResponse(
        ledger_id=ledger.id,
        ledger_name=ledger.name,
        date_from=statement_from,
        as_of_date=as_of,
        opening_balance=opening_amount,
        opening_type=opening_type,
        entries=entries,
        closing_balance=closing_amount,
        closing_type=closing_type,
    )


def _gst_period(company: Company, date_from: date | None, date_to: date | None) -> tuple[date, date]:
    start = max(date_from or company.fy_start, company.fy_start)
    end = min(date_to or company.fy_end, company.fy_end)
    if start > end:
        raise BusinessRuleError("date_from cannot be after date_to")
    return start, end


def _gst_vouchers(db: Session, company: Company, start: date, end: date):
    vouchers = list(
        db.scalars(
            select(Voucher)
            .where(
                Voucher.company_id == company.id,
                Voucher.voucher_date >= start,
                Voucher.voucher_date <= end,
                Voucher.voucher_type.in_(
                    [
                        VoucherType.SALES,
                        VoucherType.PURCHASE,
                        VoucherType.CREDIT_NOTE,
                        VoucherType.DEBIT_NOTE,
                    ]
                ),
            )
            .order_by(Voucher.voucher_date, Voucher.voucher_number)
        )
    )
    included = []
    vouchers_by_id = {voucher.id: voucher for voucher in vouchers}
    for voucher in vouchers:
        if voucher.is_reversed:
            continue
        if voucher.original_voucher_id is not None:
            original = vouchers_by_id.get(voucher.original_voucher_id)
            if voucher.voucher_type in {VoucherType.SALES, VoucherType.PURCHASE} and original is None:
                continue
            if original is not None and original.is_reversed:
                continue
        included.append(voucher)
    return included


def get_gst_register(
    db: Session,
    company: Company,
    date_from: date | None = None,
    date_to: date | None = None,
    section: str = "all",
) -> GstRegisterResponse:
    start, end = _gst_period(company, date_from, date_to)
    section = section.lower()
    if section not in {"all", "sales", "purchases"}:
        raise BusinessRuleError("section must be all, sales, or purchases")
    vouchers = _gst_vouchers(db, company, start, end)
    if section == "sales":
        vouchers = [
            voucher
            for voucher in vouchers
            if voucher.voucher_type in {VoucherType.SALES, VoucherType.CREDIT_NOTE}
        ]
    elif section == "purchases":
        vouchers = [
            voucher
            for voucher in vouchers
            if voucher.voucher_type in {VoucherType.PURCHASE, VoucherType.DEBIT_NOTE}
        ]

    party_ids = {voucher.party_ledger_id for voucher in vouchers if voucher.party_ledger_id}
    parties = {
        party.id: party
        for party in db.scalars(select(Ledger).where(Ledger.id.in_(party_ids)))
    } if party_ids else {}

    rows = []
    for voucher in vouchers:
        lines = list(
            db.scalars(
                select(VoucherItemLine).where(VoucherItemLine.voucher_id == voucher.id)
            )
        )
        taxable = ZERO
        cgst = ZERO
        sgst = ZERO
        igst = ZERO
        supply_type = None
        for line in lines:
            taxable += line.taxable_amount if line.taxable_amount is not None else line.line_total - line.tax_amount
            cgst += line.cgst_amount or ZERO
            sgst += line.sgst_amount or ZERO
            igst += line.igst_amount or ZERO
            if supply_type is None:
                supply_type = line.supply_type.value if line.supply_type else None
        sign = Decimal("-1") if voucher.voucher_type in {VoucherType.CREDIT_NOTE, VoucherType.DEBIT_NOTE} else Decimal("1")
        party = parties.get(voucher.party_ledger_id)
        rows.append(
            GstRegisterRow(
                voucher_id=voucher.id,
                voucher_date=voucher.voucher_date,
                voucher_number=voucher.voucher_number,
                voucher_type=voucher.voucher_type,
                party_name=party.name if party else None,
                party_gst_or_tax_id=party.gst_or_tax_id if party else None,
                supply_type=supply_type,
                taxable_value=_money(taxable * sign),
                cgst_amount=_money(cgst * sign),
                sgst_amount=_money(sgst * sign),
                igst_amount=_money(igst * sign),
                total_tax=_money((cgst + sgst + igst) * sign),
                gross_total=_money(voucher.total_amount * sign),
            )
        )
    totals = GstRegisterTotals(
        total_taxable=_money(sum((row.taxable_value for row in rows), ZERO)),
        total_cgst=_money(sum((row.cgst_amount for row in rows), ZERO)),
        total_sgst=_money(sum((row.sgst_amount for row in rows), ZERO)),
        total_igst=_money(sum((row.igst_amount for row in rows), ZERO)),
        total_tax=_money(sum((row.total_tax for row in rows), ZERO)),
        total_gross=_money(sum((row.gross_total for row in rows), ZERO)),
    )
    return GstRegisterResponse(
        date_from=start,
        date_to=end,
        section=section,
        rows=rows,
        totals=totals,
    )


def get_gst_summary(
    db: Session,
    company: Company,
    date_from: date | None = None,
    date_to: date | None = None,
) -> GstSummaryResponse:
    register = get_gst_register(db, company, date_from, date_to, "all")
    output = ZERO
    input_tax = ZERO
    heads = []
    for head, field in (
        ("CGST", "cgst_amount"),
        ("SGST", "sgst_amount"),
        ("IGST", "igst_amount"),
    ):
        output_head = ZERO
        input_head = ZERO
        for row in register.rows:
            amount = getattr(row, field)
            if row.voucher_type in {VoucherType.SALES, VoucherType.CREDIT_NOTE}:
                if row.voucher_type == VoucherType.SALES:
                    output_head += amount
                else:
                    output_head += amount
            elif row.voucher_type in {VoucherType.PURCHASE, VoucherType.DEBIT_NOTE}:
                input_head += amount
        net = output_head - input_head
        heads.append(GstHeadSummary(
            tax_head=head,
            output_tax=_money(output_head),
            input_tax=_money(input_head),
            net_payable=_money(net),
        ))
        output += output_head
        input_tax += input_head
    return GstSummaryResponse(
        date_from=register.date_from,
        date_to=register.date_to,
        heads=heads,
        total_output_tax=_money(output),
        total_input_tax=_money(input_tax),
        total_net_payable=_money(output - input_tax),
    )
