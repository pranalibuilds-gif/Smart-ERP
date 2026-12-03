export type UserRole = "admin" | "operator";
export type AccountNature = "ASSET" | "LIABILITY" | "INCOME" | "EXPENSE";
export type BalanceType = "DR" | "CR";
export type VoucherType =
  | "SALES"
  | "PURCHASE"
  | "PAYMENT"
  | "RECEIPT"
  | "CONTRA"
  | "JOURNAL"
  | "CREDIT_NOTE"
  | "DEBIT_NOTE";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Company {
  id: string;
  owner_id: string;
  name: string;
  address: string | null;
  tax_id: string | null;
  state: string | null;
  phone: string | null;
  email: string | null;
  fy_start: string;
  fy_end: string;
  is_active: boolean;
}

export interface AccountGroup {
  id: string;
  company_id: string;
  name: string;
  nature: AccountNature;
  parent_id: string | null;
}

export interface Ledger {
  id: string;
  company_id: string;
  group_id: string;
  group_name: string;
  nature: AccountNature;
  name: string;
  opening_balance: string;
  opening_balance_type: BalanceType;
  gst_or_tax_id: string | null;
  mobile: string | null;
  address: string | null;
  is_active: boolean;
}

export interface Unit {
  id: string;
  company_id: string;
  name: string;
  symbol: string;
}

export interface StockGroup {
  id: string;
  company_id: string;
  name: string;
}

export interface StockItem {
  id: string;
  company_id: string;
  stock_group_id: string | null;
  unit_id: string;
  name: string;
  sku: string;
  hsn_code: string | null;
  purchase_price: string;
  selling_price: string;
  tax_percent: string;
  reorder_level: string;
  is_active: boolean;
  current_stock: string;
}

export interface VoucherEntry {
  id: string;
  ledger_id: string;
  debit_amount: string;
  credit_amount: string;
}

export interface VoucherItemLine {
  id: string;
  item_id: string;
  original_item_line_id: string | null;
  quantity: string;
  rate: string;
  tax_percent: string;
  tax_amount: string;
  line_total: string;
}

export interface Voucher {
  id: string;
  voucher_type: VoucherType;
  voucher_number: string;
  voucher_date: string;
  party_ledger_id: string | null;
  narration: string | null;
  total_amount: string;
  is_reversed: boolean;
  reversed_by_voucher_id: string | null;
  original_voucher_id: string | null;
  created_by?: string;
  entries?: VoucherEntry[];
  items?: VoucherItemLine[];
}

export interface TrialBalanceRow {
  ledger_id: string | null;
  ledger_name: string;
  group_name: string;
  nature: AccountNature;
  debit: string;
  credit: string;
}

export interface TrialBalance {
  as_of_date: string;
  rows: TrialBalanceRow[];
  total_debit: string;
  total_credit: string;
  is_balanced: boolean;
}

export interface ProfitAndLoss {
  date_from: string;
  as_of_date: string;
  opening_stock: string;
  closing_stock: string;
  income_groups: { group_id: string; group_name: string; amount: string }[];
  expense_groups: { group_id: string; group_name: string; amount: string }[];
  purchase_total: string;
  other_expenses: string;
  gross_profit: string;
  total_income_side: string;
  total_expense_side: string;
  net_profit: string;
  net_loss: string;
}

export interface BalanceSheet {
  as_of_date: string;
  asset_groups: { group_id: string; group_name: string; amount: string }[];
  closing_stock: string;
  liability_groups: { group_id: string; group_name: string; amount: string }[];
  net_profit_or_loss: string;
  opening_balance_difference: string;
  total_assets: string;
  total_liabilities_and_equity: string;
  is_balanced: boolean;
}

export interface StockSummary {
  as_of_date: string;
  rows: {
    item_id: string;
    name: string;
    sku: string;
    unit_symbol: string;
    opening_qty: string;
    opening_value: string;
    inward_qty: string;
    inward_value: string;
    outward_qty: string;
    outward_value: string;
    closing_qty: string;
    closing_value: string;
    reorder_level: string;
    is_low_stock: boolean;
  }[];
  total_closing_value: string;
}

export interface LedgerStatement {
  ledger_id: string;
  ledger_name: string;
  date_from: string;
  as_of_date: string;
  opening_balance: string;
  opening_type: BalanceType;
  entries: {
    voucher_date: string;
    voucher_number: string;
    voucher_type: VoucherType;
    narration: string | null;
    debit: string;
    credit: string;
    running_balance: string;
    running_type: BalanceType;
  }[];
  closing_balance: string;
  closing_type: BalanceType;
}
