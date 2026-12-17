import type {
  BankStatementLine,
  BrsSummary,
  Cheque,
  GstRegister,
  GstSummary,
  SalesDocument,
  SalesDocumentCreateInput,
  SalesDocumentLine,
  SalesDocumentUpdateInput,
} from "@/lib/types";

export const TOKEN_STORAGE_KEY = "smarterp.access_token";
export const COMPANY_STORAGE_KEY = "smarterp.active_company";

const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000/api/v1"
).replace(/\/+$/, "");

export interface ApiOptions extends RequestInit {
  skipCompany?: boolean;
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function messageFromDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (typeof item === "object" && item !== null && "msg" in item) {
          return String(item.msg);
        }
        return "Invalid request";
      })
      .join("; ");
  }
  return "The request could not be completed.";
}

async function responseError(response: Response): Promise<ApiError> {
  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  const detail =
    typeof payload === "object" && payload !== null && "detail" in payload
      ? payload.detail
      : null;
  return new ApiError(messageFromDetail(detail), response.status);
}

function handleUnauthorized(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  window.localStorage.removeItem(COMPANY_STORAGE_KEY);
  window.localStorage.removeItem("smarterp.active_company_details");
  if (!["/login", "/register"].includes(window.location.pathname)) {
    window.dispatchEvent(new Event("smarterp:unauthorized"));
  }
}

export async function api<T>(
  path: string,
  options: ApiOptions = {},
): Promise<T> {
  const { skipCompany = false, ...init } = options;
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (typeof window !== "undefined") {
    const token = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    const companyId = window.localStorage.getItem(COMPANY_STORAGE_KEY);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (!skipCompany && companyId) headers.set("X-Company-ID", companyId);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      "SmartERP API is unreachable. Check that the backend is running.",
      0,
    );
  }

  if (response.status === 401 && typeof window !== "undefined") {
    handleUnauthorized();
  }
  if (!response.ok) throw await responseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

async function download(path: string, filename: string): Promise<void> {
  const headers = new Headers();
  if (typeof window !== "undefined") {
    const token = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    const companyId = window.localStorage.getItem(COMPANY_STORAGE_KEY);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (companyId) headers.set("X-Company-ID", companyId);
  }
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { headers, cache: "no-store" });
  } catch {
    throw new ApiError(
      "SmartERP API is unreachable. Check that the backend is running.",
      0,
    );
  }
  if (response.status === 401) handleUnauthorized();
  if (!response.ok) throw await responseError(response);
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(objectUrl);
}

export function downloadPdfInvoice(voucherId: string): Promise<void> {
  return download(`/exports/invoices/${voucherId}/pdf`, `${voucherId}.pdf`);
}

export function downloadExcelReport(
  reportType: string,
  asOfDate?: string,
  params?: Record<string, string>,
): Promise<void> {
  const search = new URLSearchParams(params ?? {});
  if (asOfDate) search.set("as_of_date", asOfDate);
  const query = search.size ? `?${search.toString()}` : "";
  return download(
    `/exports/reports/${reportType}/excel${query}`,
    `${reportType}.xlsx`,
  );
}

function queryString(params: Record<string, string | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") query.set(key, value);
  }
  const serialized = query.toString();
  return serialized ? `?${serialized}` : "";
}

export function getGstRegister(params: {
  date_from?: string;
  date_to?: string;
  section?: "all" | "sales" | "purchases";
} = {}): Promise<GstRegister> {
  return api(`/reports/gst-register${queryString(params)}`);
}

export function getGstSummary(params: {
  date_from?: string;
  date_to?: string;
} = {}): Promise<GstSummary> {
  return api(`/reports/gst-summary${queryString(params)}`);
}

export function importBankStatementCsv(
  bankLedgerId: string,
  file: File,
): Promise<{ imported_count: number; skipped_duplicate_count: number; statement_lines: { id: string; txn_date: string }[] }> {
  const form = new FormData();
  form.append("file", file);
  return api(`/banking/statements/import?bank_ledger_id=${encodeURIComponent(bankLedgerId)}`, {
    method: "POST",
    body: form,
  });
}

export function listBankStatements(params: {
  bank_ledger_id: string;
  status?: string;
  date_from?: string;
  date_to?: string;
}): Promise<BankStatementLine[]> {
  return api(`/banking/statements${queryString(params)}`);
}

export function matchStatementLine(
  lineId: string,
  voucherEntryId: string,
  clearedDate?: string,
): Promise<BankStatementLine> {
  return api(`/banking/statements/${lineId}/match`, {
    method: "POST",
    body: JSON.stringify({ voucher_entry_id: voucherEntryId, cleared_date: clearedDate }),
  });
}

export function unmatchStatementLine(lineId: string): Promise<BankStatementLine> {
  return api(`/banking/statements/${lineId}/unmatch`, { method: "POST" });
}

export function ignoreStatementLine(lineId: string): Promise<BankStatementLine> {
  return api(`/banking/statements/${lineId}/ignore`, { method: "POST" });
}

export function getBrsSummary(
  bankLedgerId: string,
  asOfDate?: string,
): Promise<BrsSummary> {
  return api(`/banking/reconciliation-summary${queryString({
    bank_ledger_id: bankLedgerId,
    as_of_date: asOfDate,
  })}`);
}

export function createCheque(payload: Partial<Cheque> & {
  bank_ledger_id: string;
  cheque_number: string;
  cheque_date: string;
  amount: string;
  cheque_type: "ISSUED" | "RECEIVED";
}): Promise<Cheque> {
  return api("/banking/cheques", { method: "POST", body: JSON.stringify(payload) });
}

export function listCheques(params: {
  bank_ledger_id?: string;
  status?: string;
  cheque_type?: string;
  date_from?: string;
  date_to?: string;
  is_pdc?: boolean;
} = {}): Promise<Cheque[]> {
  return api(`/banking/cheques${queryString(Object.fromEntries(
    Object.entries(params).map(([key, value]) => [key, value === undefined ? undefined : String(value)]),
  ))}`);
}

export function updateChequeStatus(
  chequeId: string,
  payload: { status: Cheque["status"]; event_date?: string; bounce_reason?: string },
): Promise<Cheque> {
  return api(`/banking/cheques/${chequeId}/status`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createSalesDocument(payload: SalesDocumentCreateInput): Promise<SalesDocument> {
  return api("/sales-documents", { method: "POST", body: JSON.stringify(payload) });
}

export function listSalesDocuments(params: {
  document_type?: string;
  status?: string;
  party_ledger_id?: string;
  date_from?: string;
  date_to?: string;
} = {}): Promise<SalesDocument[]> {
  return api(`/sales-documents${queryString(params)}`);
}

export function getSalesDocument(
  documentId: string,
): Promise<{ document: SalesDocument; lines: SalesDocumentLine[] }> {
  return api(`/sales-documents/${documentId}`);
}

export function updateDraftSalesDocument(
  documentId: string,
  payload: SalesDocumentUpdateInput,
): Promise<SalesDocument> {
  return api(`/sales-documents/${documentId}`, { method: "PATCH", body: JSON.stringify(payload) });
}

export function transitionSalesDocumentStatus(
  documentId: string,
  status: SalesDocument["status"],
): Promise<SalesDocument> {
  return api(`/sales-documents/${documentId}/status`, {
    method: "POST",
    body: JSON.stringify({ status }),
  });
}

export function convertSalesDocument(
  documentId: string,
  voucherDate?: string,
): Promise<{ id: string }> {
  return api(`/sales-documents/${documentId}/convert`, {
    method: "POST",
    body: JSON.stringify({ voucher_date: voucherDate }),
  });
}
