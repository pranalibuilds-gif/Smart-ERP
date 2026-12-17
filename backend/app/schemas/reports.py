from datetime import date
from decimal import Decimal
from enum import Enum
from uuid import UUID

from pydantic import BaseModel

from app.models.accounting import AccountNature, BalanceType
from app.models.voucher import VoucherType


class TrialBalanceRow(BaseModel):
    ledger_id: UUID | None
    ledger_name: str
    group_name: str
    nature: AccountNature
    debit: Decimal
    credit: Decimal


class TrialBalanceResponse(BaseModel):
    as_of_date: date
    rows: list[TrialBalanceRow]
    total_debit: Decimal
    total_credit: Decimal
    is_balanced: bool


class FinancialGroupRow(BaseModel):
    group_id: UUID
    group_name: str
    amount: Decimal


class ProfitAndLossResponse(BaseModel):
    date_from: date
    as_of_date: date
    opening_stock: Decimal
    closing_stock: Decimal
    income_groups: list[FinancialGroupRow]
    expense_groups: list[FinancialGroupRow]
    purchase_total: Decimal
    other_expenses: Decimal
    gross_profit: Decimal
    total_income_side: Decimal
    total_expense_side: Decimal
    net_profit: Decimal
    net_loss: Decimal


class BalanceSheetGroup(BaseModel):
    group_id: UUID
    group_name: str
    amount: Decimal


class BalanceSheetResponse(BaseModel):
    as_of_date: date
    asset_groups: list[BalanceSheetGroup]
    closing_stock: Decimal
    liability_groups: list[BalanceSheetGroup]
    net_profit_or_loss: Decimal
    opening_balance_difference: Decimal
    total_assets: Decimal
    total_liabilities_and_equity: Decimal
    is_balanced: bool


class StockSummaryRow(BaseModel):
    item_id: UUID
    name: str
    sku: str
    unit_symbol: str
    opening_qty: Decimal
    opening_value: Decimal
    inward_qty: Decimal
    inward_value: Decimal
    outward_qty: Decimal
    outward_value: Decimal
    closing_qty: Decimal
    closing_value: Decimal
    reorder_level: Decimal
    is_low_stock: bool


class StockSummaryResponse(BaseModel):
    as_of_date: date
    rows: list[StockSummaryRow]
    total_closing_value: Decimal


class StatementLine(BaseModel):
    voucher_date: date
    voucher_number: str
    voucher_type: VoucherType
    narration: str | None
    debit: Decimal
    credit: Decimal
    running_balance: Decimal
    running_type: BalanceType


class LedgerStatementResponse(BaseModel):
    ledger_id: UUID
    ledger_name: str
    date_from: date
    as_of_date: date
    opening_balance: Decimal
    opening_type: BalanceType
    entries: list[StatementLine]
    closing_balance: Decimal
    closing_type: BalanceType


class ReportType(str, Enum):
    TRIAL_BALANCE = "trial-balance"
    PROFIT_LOSS = "profit-loss"
    BALANCE_SHEET = "balance-sheet"
    STOCK_SUMMARY = "stock-summary"
    GST_REGISTER = "gst-register"
    GST_SUMMARY = "gst-summary"


class GstRegisterRow(BaseModel):
    voucher_id: UUID
    voucher_date: date
    voucher_number: str
    voucher_type: VoucherType
    party_name: str | None
    party_gst_or_tax_id: str | None
    supply_type: str | None
    taxable_value: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    total_tax: Decimal
    gross_total: Decimal


class GstRegisterTotals(BaseModel):
    total_taxable: Decimal
    total_cgst: Decimal
    total_sgst: Decimal
    total_igst: Decimal
    total_tax: Decimal
    total_gross: Decimal


class GstRegisterResponse(BaseModel):
    date_from: date
    date_to: date
    section: str
    rows: list[GstRegisterRow]
    totals: GstRegisterTotals


class GstHeadSummary(BaseModel):
    tax_head: str
    output_tax: Decimal
    input_tax: Decimal
    net_payable: Decimal


class GstSummaryResponse(BaseModel):
    date_from: date
    date_to: date
    heads: list[GstHeadSummary]
    total_output_tax: Decimal
    total_input_tax: Decimal
    total_net_payable: Decimal
