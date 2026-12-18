export type UserRole = "admin" | "operator";
export type AccountNature = "ASSET" | "LIABILITY" | "INCOME" | "EXPENSE";
export type BalanceType = "DR" | "CR";
export type CompanyRole =
  | "OWNER"
  | "ACCOUNTANT"
  | "BILLING_OPERATOR"
  | "VIEWER";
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
  state_code?: string | null;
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
  state_code?: string | null;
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
  taxable_amount?: string | null;
  supply_type?: "INTRA_STATE" | "INTER_STATE" | "NONE" | null;
  cgst_rate?: string | null;
  cgst_amount?: string | null;
  sgst_rate?: string | null;
  sgst_amount?: string | null;
  igst_rate?: string | null;
  igst_amount?: string | null;
}

export interface GstRegisterRow {
  voucher_id: string;
  voucher_date: string;
  voucher_number: string;
  voucher_type: VoucherType;
  party_name: string | null;
  party_gst_or_tax_id: string | null;
  supply_type: string | null;
  taxable_value: string;
  cgst_amount: string;
  sgst_amount: string;
  igst_amount: string;
  total_tax: string;
  gross_total: string;
}

export interface GstRegister {
  date_from: string;
  date_to: string;
  section: string;
  rows: GstRegisterRow[];
  totals: {
    total_taxable: string;
    total_cgst: string;
    total_sgst: string;
    total_igst: string;
    total_tax: string;
    total_gross: string;
  };
}

export interface GstSummary {
  date_from: string;
  date_to: string;
  heads: { tax_head: string; output_tax: string; input_tax: string; net_payable: string }[];
  total_output_tax: string;
  total_input_tax: string;
  total_net_payable: string;
}

export interface BankStatementLine {
  id: string;
  txn_date: string;
  description: string;
  reference_no: string | null;
  withdrawal_amount: string;
  deposit_amount: string;
  running_balance: string | null;
  status: "UNMATCHED" | "MATCHED" | "IGNORED";
  matched_voucher_entry_id: string | null;
  cleared_date: string | null;
}

export interface BrsSummary {
  bank_ledger_id: string;
  as_of_date: string;
  balance_as_per_books: string;
  unpresented_payments: string;
  uncleared_deposits: string;
  reconciled_bank_balance: string;
  latest_statement_balance: string | null;
  unreconciled_difference: string | null;
}

export interface Cheque {
  id: string;
  bank_ledger_id: string;
  party_ledger_id: string | null;
  voucher_id: string | null;
  cheque_number: string;
  cheque_date: string;
  amount: string;
  cheque_type: "ISSUED" | "RECEIVED";
  status: "PENDING" | "DEPOSITED" | "CLEARED" | "BOUNCED" | "CANCELLED";
  deposited_date: string | null;
  cleared_date: string | null;
  bounced_date: string | null;
  bounce_reason: string | null;
  notes: string | null;
}

export interface SalesDocumentLine {
  id?: string;
  item_id: string;
  quantity: string;
  rate: string;
  tax_percent: string;
  taxable_amount: string;
  cgst_amount: string;
  sgst_amount: string;
  igst_amount: string;
  tax_amount: string;
  line_total: string;
}

export interface SalesDocument {
  id: string;
  company_id: string;
  document_type: "QUOTATION" | "ESTIMATE" | "PROFORMA";
  document_number: string;
  document_date: string;
  valid_until: string | null;
  party_ledger_id: string;
  sales_ledger_id: string;
  supply_type: string;
  taxable_total: string;
  cgst_total: string;
  sgst_total: string;
  igst_total: string;
  tax_total: string;
  gross_total: string;
  status: "DRAFT" | "SENT" | "APPROVED" | "CONVERTED" | "EXPIRED" | "CANCELLED";
  notes: string | null;
  converted_voucher_id: string | null;
  lines?: SalesDocumentLine[];
}

export interface SalesDocumentLineInput {
  item_id: string;
  quantity: string;
  rate: string;
  tax_percent?: string | null;
}

export interface SalesDocumentCreateInput {
  document_type: SalesDocument["document_type"];
  document_date: string;
  valid_until?: string | null;
  party_ledger_id: string;
  sales_ledger_id: string;
  notes?: string | null;
  items: SalesDocumentLineInput[];
}

export interface SalesDocumentUpdateInput {
  document_date?: string;
  valid_until?: string | null;
  party_ledger_id?: string;
  sales_ledger_id?: string;
  notes?: string | null;
  items?: SalesDocumentLineInput[];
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

export interface CompanyMember {
  id: string;
  company_id: string;
  user_id: string | null;
  invited_email: string;
  role: CompanyRole;
  status: "ACTIVE" | "INVITED" | "REVOKED";
  invited_by: string;
  created_at: string;
  updated_at: string;
}

export interface AuditLogEntry {
  id: string;
  company_id: string;
  user_id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface Warehouse {
  id: string;
  company_id: string;
  name: string;
  code: string;
  address: string | null;
  is_default: boolean;
  is_active: boolean;
}

export interface StockTransferInput {
  transfer_date: string;
  item_id: string;
  quantity: string;
  source_warehouse_id: string;
  destination_warehouse_id: string;
  narration?: string | null;
}

export interface StockTransferResult {
  voucher_id: string;
  voucher_number: string;
  voucher_date: string;
  item_id: string;
  source_warehouse_id: string;
  destination_warehouse_id: string;
  quantity: string;
  total_value: string;
}

export type RecurringFrequency = "WEEKLY" | "MONTHLY" | "QUARTERLY" | "YEARLY";
export type RecurringStatus = "ACTIVE" | "PAUSED" | "COMPLETED";
export type RecurringVoucherType = "PAYMENT" | "RECEIPT" | "CONTRA" | "JOURNAL";

export interface RecurringVoucherPayload {
  voucher_type: RecurringVoucherType;
  narration?: string | null;
  entries: {
    ledger_id: string;
    debit_amount: string;
    credit_amount: string;
  }[];
}

export interface RecurringTemplate {
  id: string;
  company_id: string;
  name: string;
  voucher_type: RecurringVoucherType;
  frequency: RecurringFrequency;
  start_date: string;
  next_run_date: string;
  end_date: string | null;
  last_run_date: string | null;
  last_voucher_id: string | null;
  status: RecurringStatus;
  payload: RecurringVoucherPayload;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface RecurringTemplateCreateInput {
  name: string;
  frequency: RecurringFrequency;
  start_date: string;
  end_date?: string | null;
  payload: RecurringVoucherPayload;
}

export interface RecurringTemplateUpdateInput {
  name?: string;
  frequency?: RecurringFrequency;
  end_date?: string | null;
  status?: RecurringStatus;
  payload?: RecurringVoucherPayload;
}

export interface RecurringRunResult {
  template: RecurringTemplate;
  voucher_id: string;
}

export interface GlobalSearchResult {
  entity_type: "ledger" | "stock_item" | "voucher" | "sales_document";
  id: string;
  title: string;
  subtitle: string | null;
  route: string;
}

export interface EmailOutboxEntry {
  id: string;
  to_email: string;
  subject: string;
  attachment_type: string | null;
  attachment_entity_id: string | null;
  status: "PENDING" | "SENT" | "FAILED";
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface StockLayer {
  id: string;
  item_id: string;
  warehouse_id: string;
  item_name: string;
  sku: string;
  source_voucher_id: string | null;
  received_date: string;
  initial_qty: string;
  remaining_qty: string;
  unit_cost: string;
  remaining_value: string;
}

export interface InventoryMovement {
  id: string;
  voucher_id: string;
  voucher_number: string;
  voucher_date: string;
  item_id: string;
  warehouse_id: string;
  item_name: string;
  direction: "IN" | "OUT";
  quantity: string;
  rate: string;
  total_value: string;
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
