"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { api, downloadExcelReport, getStockSummary, listWarehouses } from "@/lib/api";
import { money, quantity, todayForCompany } from "@/lib/format";
import type {
  BalanceSheet,
  Ledger,
  LedgerStatement,
  ProfitAndLoss,
  StockSummary,
  TrialBalance,
  Warehouse,
} from "@/lib/types";
import { useAuthCompany } from "@/context/AuthCompanyContext";

type ReportKind =
  | "trial-balance"
  | "profit-loss"
  | "balance-sheet"
  | "stock-summary"
  | "ledger-statement";

type ReportData =
  | TrialBalance
  | ProfitAndLoss
  | BalanceSheet
  | StockSummary
  | LedgerStatement;

const reportNames: Record<ReportKind, string> = {
  "trial-balance": "Trial Balance",
  "profit-loss": "Profit & Loss",
  "balance-sheet": "Balance Sheet",
  "stock-summary": "Stock Summary",
  "ledger-statement": "Ledger Statement",
};

const reportLinks: { href: string; label: string }[] = [
  { href: "/reports/trial-balance", label: "Trial balance" },
  { href: "/reports/profit-loss", label: "Profit & loss" },
  { href: "/reports/balance-sheet", label: "Balance sheet" },
  { href: "/reports/stock-summary", label: "Stock summary" },
  { href: "/reports/ledger-statement", label: "Ledger statement" },
];

export function ReportView({ kind }: { kind: ReportKind }) {
  const { activeCompany } = useAuthCompany();
  const searchParams = useSearchParams();
  const pathname = usePathname();
  const router = useRouter();
  const [asOfDate, setAsOfDate] = useState(() =>
    todayForCompany(activeCompany?.fy_start, activeCompany?.fy_end),
  );
  const warehouseId = searchParams.get("warehouse_id") ?? "";
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [dateFrom, setDateFrom] = useState(activeCompany?.fy_start ?? "");
  const [ledgerId, setLedgerId] = useState("");
  const [ledgers, setLedgers] = useState<Ledger[]>([]);
  const [report, setReport] = useState<ReportData | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const endpoint =
    kind === "ledger-statement"
      ? `/reports/ledgers/${ledgerId}/statement?date_from=${encodeURIComponent(dateFrom)}&as_of_date=${encodeURIComponent(asOfDate)}`
      : kind === "stock-summary"
        ? `/reports/${kind}?as_of_date=${encodeURIComponent(asOfDate)}${warehouseId ? `&warehouse_id=${encodeURIComponent(warehouseId)}` : ""}`
        : `/reports/${kind}?as_of_date=${encodeURIComponent(asOfDate)}`;

  const loadReport = useCallback(async () => {
    if (kind === "ledger-statement" && !ledgerId) return;
    setError("");
    setBusy(true);
    try {
      const payload = kind === "stock-summary"
        ? await getStockSummary(asOfDate, warehouseId || undefined)
        : await api<ReportData>(endpoint);
      setReport(payload);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load report.");
    } finally {
      setBusy(false);
    }
  }, [asOfDate, endpoint, kind, ledgerId, warehouseId]);

  useEffect(() => {
    if (kind === "stock-summary") {
      void listWarehouses()
        .then(setWarehouses)
        .catch((reason: unknown) => {
          setError(reason instanceof Error ? reason.message : "Could not load warehouses.");
        });
    }
  }, [kind]);

  useEffect(() => {
    if (kind === "ledger-statement") {
      void api<Ledger[]>("/masters/ledgers")
        .then((rows) => {
          setLedgers(rows);
          const selectedLedgerId = ledgerId || rows[0]?.id;
          if (!ledgerId && selectedLedgerId) setLedgerId(selectedLedgerId);
          if (selectedLedgerId) {
            const query = new URLSearchParams({
              date_from: dateFrom,
              as_of_date: asOfDate,
            });
            void api<LedgerStatement>(
              `/reports/ledgers/${selectedLedgerId}/statement?${query.toString()}`,
            )
              .then(setReport)
              .catch((reason: unknown) => {
                setError(reason instanceof Error ? reason.message : "Could not load statement.");
              });
          }
        })
        .catch((reason: unknown) => {
          setError(reason instanceof Error ? reason.message : "Could not load ledgers.");
        });
      return;
    }
    void api<ReportData>(endpoint)
      .then(setReport)
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load report.");
      });
  }, [asOfDate, dateFrom, endpoint, kind, ledgerId, warehouseId]);

  const balanceStatus =
    report && "is_balanced" in report ? report.is_balanced : null;

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <p className="eyebrow">FINANCIAL REPORTS</p>
          <h1>{reportNames[kind]}</h1>
          <p className="muted">A clear view of your company position and activity.</p>
        </div>
        {balanceStatus !== null && (
          <span className={balanceStatus ? "balance-badge balanced" : "balance-badge unbalanced"}>
            {balanceStatus ? "✓ Balanced" : "Needs review"}
          </span>
        )}
      </div>
      <nav className="tabs report-tabs" aria-label="Reports">
        {reportLinks.map((item) => (
          <Link
            className={item.href.endsWith(kind) ? "tab active" : "tab"}
            href={item.href}
            key={item.href}
          >
            {item.label}
          </Link>
        ))}
      </nav>
      <section className="panel report-toolbar">
        {kind === "ledger-statement" && (
          <label className="field">
            <span>Ledger</span>
            <select onChange={(event) => setLedgerId(event.target.value)} value={ledgerId}>
              <option value="">Select ledger</option>
              {ledgers.map((ledger) => (
                <option key={ledger.id} value={ledger.id}>{ledger.name}</option>
              ))}
            </select>
          </label>
        )}
        {kind === "stock-summary" && (
          <label className="field">
            <span>Warehouse</span>
            <select
              onChange={(event) => {
                const params = new URLSearchParams(searchParams.toString());
                if (event.target.value) params.set("warehouse_id", event.target.value);
                else params.delete("warehouse_id");
                const query = params.toString();
                router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
              }}
              value={warehouseId}
            >
              <option value="">All warehouses</option>
              {warehouses.filter((warehouse) => warehouse.is_active).map((warehouse) => (
                <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>
              ))}
            </select>
          </label>
        )}
        {kind === "ledger-statement" && (
          <label className="field">
            <span>From</span>
            <input onChange={(event) => setDateFrom(event.target.value)} type="date" value={dateFrom} />
          </label>
        )}
        <label className="field">
          <span>As of date</span>
          <input onChange={(event) => setAsOfDate(event.target.value)} type="date" value={asOfDate} />
        </label>
        <button className="button button-secondary" disabled={busy || (kind === "ledger-statement" && !ledgerId)} onClick={() => void loadReport()}>
          {busy ? "Loading…" : "Apply filters"}
        </button>
        {kind !== "ledger-statement" && (
          <button
            className="button button-primary"
            onClick={() => void downloadExcelReport(kind, asOfDate).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not download Excel report."))}
          >
            ↓ Export Excel
          </button>
        )}
      </section>
      {error && <p className="form-error" role="alert">{error}</p>}
      {report && <ReportContents kind={kind} report={report} />}
    </div>
  );
}

function ReportContents({
  kind,
  report,
}: {
  kind: ReportKind;
  report: ReportData;
}) {
  if (kind === "trial-balance" && "rows" in report && "total_debit" in report) {
    return (
      <section className="panel report-panel">
        <ReportTitle title="Ledger balances" subtitle={`As of ${report.as_of_date}`} />
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Ledger</th><th>Group</th><th>Nature</th><th className="align-right">Debit</th><th className="align-right">Credit</th></tr></thead>
          <tbody>{report.rows.map((row) => <tr key={row.ledger_id ?? row.ledger_name}><td><strong>{row.ledger_name}</strong></td><td>{row.group_name}</td><td><span className="tag">{row.nature}</span></td><td className="align-right">{money(row.debit)}</td><td className="align-right">{money(row.credit)}</td></tr>)}</tbody>
          <tfoot><tr><th colSpan={3}>Total</th><th className="align-right">{money(report.total_debit)}</th><th className="align-right">{money(report.total_credit)}</th></tr></tfoot>
        </table></div>
      </section>
    );
  }
  if (kind === "profit-loss" && "income_groups" in report) {
    return (
      <div className="report-columns">
        <section className="panel report-panel"><ReportTitle title="Income" subtitle={`For period ending ${report.as_of_date}`} /><AmountRows rows={[...report.income_groups.map((row) => [row.group_name, row.amount] as [string, string]), ["Closing stock", report.closing_stock]]} total={report.total_income_side} /></section>
        <section className="panel report-panel"><ReportTitle title="Expenses" subtitle="Purchases and operating expenses" /><AmountRows rows={[["Opening stock", report.opening_stock], ...report.expense_groups.map((row) => [row.group_name, row.amount] as [string, string])]} total={report.total_expense_side} /></section>
        <section className="panel result-card"><span>Net result</span><strong>{money(report.net_profit || report.net_loss)}</strong><small>{Number(report.net_profit) > 0 ? "Net profit" : Number(report.net_loss) > 0 ? "Net loss" : "Break-even"}</small></section>
      </div>
    );
  }
  if (kind === "balance-sheet" && "asset_groups" in report) {
    return (
      <div className="report-columns">
        <section className="panel report-panel"><ReportTitle title="Assets" subtitle={`As of ${report.as_of_date}`} /><AmountRows rows={[...report.asset_groups.map((row) => [row.group_name, row.amount] as [string, string]), ["Closing stock", report.closing_stock]]} total={report.total_assets} /></section>
        <section className="panel report-panel"><ReportTitle title="Liabilities & equity" subtitle="Claims on company assets" /><AmountRows rows={[...report.liability_groups.map((row) => [row.group_name, row.amount] as [string, string]), ["Net profit / loss", report.net_profit_or_loss], ["Opening balance difference", report.opening_balance_difference]]} total={report.total_liabilities_and_equity} /></section>
      </div>
    );
  }
  if (kind === "stock-summary" && "total_closing_value" in report) {
    return (
      <section className="panel report-panel">
        <ReportTitle title="Inventory valuation" subtitle={`FIFO position as of ${report.as_of_date}`} />
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Item</th><th>SKU</th><th>Unit</th><th className="align-right">Opening</th><th className="align-right">Inward</th><th className="align-right">Outward</th><th className="align-right">Closing qty</th><th className="align-right">Closing value</th><th>Status</th></tr></thead>
          <tbody>{report.rows.map((row) => <tr key={row.item_id}><td><strong>{row.name}</strong></td><td className="mono">{row.sku}</td><td>{row.unit_symbol}</td><td className="align-right">{quantity(row.opening_qty)}</td><td className="align-right">{quantity(row.inward_qty)}</td><td className="align-right">{quantity(row.outward_qty)}</td><td className="align-right">{quantity(row.closing_qty)}</td><td className="align-right">{money(row.closing_value)}</td><td>{row.is_low_stock ? <span className="status-badge warning-badge">Reorder</span> : <span className="status-badge">Healthy</span>}</td></tr>)}</tbody>
          <tfoot><tr><th colSpan={7}>Total closing stock</th><th className="align-right">{money(report.total_closing_value)}</th><th /></tr></tfoot>
        </table></div>
      </section>
    );
  }
  if (kind === "ledger-statement" && "ledger_name" in report) {
    return (
      <section className="panel report-panel">
        <ReportTitle title={report.ledger_name} subtitle={`${report.date_from} — ${report.as_of_date} · Opening ${money(report.opening_balance)} ${report.opening_type}`} />
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Date</th><th>Voucher</th><th>Type</th><th>Narration</th><th className="align-right">Debit</th><th className="align-right">Credit</th><th className="align-right">Balance</th></tr></thead>
          <tbody>{report.entries.map((entry, index) => <tr key={`${entry.voucher_number}-${index}`}><td>{entry.voucher_date}</td><td className="mono">{entry.voucher_number}</td><td>{entry.voucher_type.replaceAll("_", " ")}</td><td>{entry.narration ?? "—"}</td><td className="align-right">{money(entry.debit)}</td><td className="align-right">{money(entry.credit)}</td><td className="align-right">{money(entry.running_balance)} {entry.running_type}</td></tr>)}</tbody>
          <tfoot><tr><th colSpan={6}>Closing balance</th><th className="align-right">{money(report.closing_balance)} {report.closing_type}</th></tr></tfoot>
        </table></div>
      </section>
    );
  }
  return <div className="empty-state"><strong>No report data</strong><p>Try changing the report filters.</p></div>;
}

function ReportTitle({ title, subtitle }: { title: string; subtitle: string }) {
  return <div className="section-heading report-title"><div><h2>{title}</h2><p className="muted">{subtitle}</p></div></div>;
}

function AmountRows({ rows, total }: { rows: [string, string][]; total: string }) {
  return (
    <div className="amount-rows">
      {rows.map(([label, amount], index) => <div className="amount-row" key={`${label}-${index}`}><span>{label}</span><strong>{money(amount)}</strong></div>)}
      <div className="amount-row amount-total"><span>Total</span><strong>{money(total)}</strong></div>
    </div>
  );
}
