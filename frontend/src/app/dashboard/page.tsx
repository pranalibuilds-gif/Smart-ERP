"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";
import { money } from "@/lib/format";
import { useCompanyRole } from "@/hooks/useCompanyRole";
import type { StockSummary, TrialBalance, Voucher } from "@/lib/types";

export default function DashboardPage() {
  const { role } = useCompanyRole();
  const [trial, setTrial] = useState<TrialBalance | null>(null);
  const [stock, setStock] = useState<StockSummary | null>(null);
  const [vouchers, setVouchers] = useState<Voucher[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const [trialBalance, stockSummary, recent] = await Promise.all([
        api<TrialBalance>("/reports/trial-balance"),
        api<StockSummary>("/reports/stock-summary"),
        api<Voucher[]>("/vouchers?include_reversed=true"),
      ]);
      setTrial(trialBalance);
      setStock(stockSummary);
      setVouchers(recent.slice(0, 6));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load overview.");
    }
  }, []);

  useEffect(() => {
    void Promise.all([
      api<TrialBalance>("/reports/trial-balance"),
      api<StockSummary>("/reports/stock-summary"),
      api<Voucher[]>("/vouchers?include_reversed=true"),
    ])
      .then(([trialBalance, stockSummary, recent]) => {
        setTrial(trialBalance);
        setStock(stockSummary);
        setVouchers(recent.slice(0, 6));
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load overview.");
      });
  }, []);

  const sumGroups = (groupNames: string[], side: "debit" | "credit") =>
    trial?.rows
      .filter((row) => groupNames.includes(row.group_name))
      .reduce((total, row) => total + Number(row[side]), 0) ?? 0;
  const cashAndBank = sumGroups(["Cash-in-Hand", "Bank Accounts"], "debit") -
    sumGroups(["Cash-in-Hand", "Bank Accounts"], "credit");
  const receivables = sumGroups(["Sundry Debtors"], "debit") -
    sumGroups(["Sundry Debtors"], "credit");
  const payables = sumGroups(["Sundry Creditors"], "credit") -
    sumGroups(["Sundry Creditors"], "debit");

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <p className="eyebrow">BUSINESS OVERVIEW</p>
          <h1>Good work starts with clear books.</h1>
          <p className="muted">
            Your company position at {trial?.as_of_date ?? "the end of the financial year"}.
          </p>
        </div>
        <button className="button button-secondary" onClick={() => void load()}>
          ↻ Refresh
        </button>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}

      <section className="kpi-grid">
        <KpiCard label="Cash & bank" value={money(cashAndBank)} detail="Available funds" accent="green" />
        <KpiCard label="Receivables" value={money(receivables)} detail="Customer balances" accent="blue" />
        <KpiCard label="Payables" value={money(payables)} detail="Supplier balances" accent="amber" />
        <KpiCard label="Closing stock" value={money(stock?.total_closing_value)} detail="FIFO valuation" accent="violet" />
        <KpiCard label="Low-stock alerts" value={String(stock?.rows.filter((row) => row.is_low_stock).length ?? "—")} detail="Items below reorder level" accent="amber" />
      </section>

      <section className="dashboard-grid">
        <div className="panel recent-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">ACTIVITY</p>
              <h2>Recent vouchers</h2>
            </div>
            <Link className="text-link" href="/vouchers">View register →</Link>
          </div>
          {vouchers.length ? (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr><th>Voucher</th><th>Date</th><th>Number</th><th className="align-right">Amount</th><th>Status</th></tr>
                </thead>
                <tbody>
                  {vouchers.map((voucher) => (
                    <tr key={voucher.id}>
                      <td><Link className="table-link" href={`/vouchers/${voucher.id}`}>{voucher.voucher_type.replaceAll("_", " ")}</Link></td>
                      <td>{voucher.voucher_date}</td>
                      <td className="mono">{voucher.voucher_number}</td>
                      <td className="align-right">{money(voucher.total_amount)}</td>
                      <td><span className={voucher.is_reversed ? "status-badge muted-badge" : "status-badge"}>{voucher.is_reversed ? "Reversed" : "Posted"}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty-inline">
              <p>No vouchers have been posted yet.</p>
              <Link className="button button-primary" href="/vouchers/new?type=SALES">Create first invoice</Link>
            </div>
          )}
        </div>
        <div className="panel shortcut-panel">
          <p className="eyebrow">QUICK ENTRY</p>
          <h2>Keep moving.</h2>
          <p className="muted">A few keys take you straight to the next task.</p>
          <div className="shortcut-list">
            <Shortcut keys="F5" label="Payment" href="/vouchers/new?type=PAYMENT" />
            <Shortcut keys="F6" label="Receipt" href="/vouchers/new?type=RECEIPT" />
            <Shortcut keys="F7" label="Journal / Contra" href="/vouchers/new?type=JOURNAL" />
            <Shortcut keys="F8" label="Sales invoice" href="/vouchers/new?type=SALES" />
            <Shortcut keys="F9" label="Purchase bill" href="/vouchers/new?type=PURCHASE" />
          </div>
        </div>
      </section>

      <section className="quick-links">
        <Link href="/masters" className="quick-link"><span>01</span><strong>Set up masters</strong><small>Ledgers, units & items</small></Link>
        <Link href="/reports/profit-loss" className="quick-link"><span>02</span><strong>Review performance</strong><small>Profit & loss statement</small></Link>
        <Link href="/reports/stock-summary" className="quick-link"><span>03</span><strong>Check inventory</strong><small>FIFO stock position</small></Link>
        <Link href="/reports/gst-register" className="quick-link"><span>04</span><strong>GST compliance</strong><small>Register & ITC summary</small></Link>
        <Link href="/banking" className="quick-link"><span>05</span><strong>Reconcile bank</strong><small>Statements & cheques</small></Link>
        <Link href="/sales-documents" className="quick-link"><span>06</span><strong>Pre-billing</strong><small>Quotations & proforma</small></Link>
        <Link href="/inventory/warehouses" className="quick-link"><span>07</span><strong>Warehouses</strong><small>Stock locations & transfers</small></Link>
        <Link href="/vouchers/recurring" className="quick-link"><span>08</span><strong>Recurring vouchers</strong><small>Review scheduled entries</small></Link>
        {(role === "OWNER" || role === "ACCOUNTANT") && <Link href="/settings/team" className="quick-link"><span>09</span><strong>Team & audit</strong><small>Membership and activity</small></Link>}
        {(role === "OWNER" || role === "ACCOUNTANT") && <Link href="/exports/outbox" className="quick-link"><span>10</span><strong>Email outbox</strong><small>Invoice delivery status</small></Link>}
      </section>
    </div>
  );
}

function KpiCard({
  label,
  value,
  detail,
  accent,
}: {
  label: string;
  value: string;
  detail: string;
  accent: string;
}) {
  return (
    <article className={`kpi-card accent-${accent}`}>
      <span className="kpi-accent" />
      <span className="kpi-label">{label}</span>
      <strong className="kpi-value">{value}</strong>
      <span className="kpi-detail">{detail}</span>
    </article>
  );
}

function Shortcut({
  keys,
  label,
  href,
}: {
  keys: string;
  label: string;
  href: string;
}) {
  return (
    <Link href={href} className="shortcut-row">
      <kbd>{keys}</kbd><span>{label}</span><span className="arrow">→</span>
    </Link>
  );
}
