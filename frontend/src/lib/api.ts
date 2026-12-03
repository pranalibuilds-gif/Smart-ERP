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
): Promise<void> {
  const query = asOfDate
    ? `?as_of_date=${encodeURIComponent(asOfDate)}`
    : "";
  return download(
    `/exports/reports/${reportType}/excel${query}`,
    `${reportType}.xlsx`,
  );
}
