"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { downloadExcelReport, getGstRegister } from "@/lib/api";
import { money } from "@/lib/format";
import type { GstRegister } from "@/lib/types";

export default function GstRegisterPage() {
  const [report, setReport] = useState<GstRegister | null>(null);
  const [section, setSection] = useState<"all" | "sales" | "purchases">("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    setBusy(true);
    setError("");
    try {
      setReport(await getGstRegister({ date_from: dateFrom, date_to: dateTo, section }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load GST register.");
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void getGstRegister().then(setReport).catch((reason: unknown) =>
      setError(reason instanceof Error ? reason.message : "Could not load GST register."),
    );
  }, []);

  return (
    <div className="page-stack">
      <div className="page-heading"><div><p className="eyebrow">GST COMPLIANCE</p><h1>GST Register</h1><p className="muted">Posted sales, purchases and returns, with returns shown as negative values.</p></div>
        <button className="button button-secondary" disabled={!report} onClick={() => void downloadExcelReport("gst-register", undefined, { date_from: report?.date_from ?? "", date_to: report?.date_to ?? "", section })}>Export Excel</button>
      </div>
      <div className="tabs">
        <Link className="tab" href="/reports/gst-summary">GST Summary / ITC →</Link>
      </div>
      <section className="panel filter-panel">
        <div className="form-row">
          <label className="field"><span>Section</span><select value={section} onChange={(e) => setSection(e.target.value as typeof section)}><option value="all">All</option><option value="sales">Sales</option><option value="purchases">Purchases</option></select></label>
          <label className="field"><span>From</span><input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} /></label>
          <label className="field"><span>To</span><input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} /></label>
          <button className="button button-primary" disabled={busy} onClick={() => void load()}>{busy ? "Loading…" : "Apply filters"}</button>
        </div>
      </section>
      {error && <p className="form-error" role="alert">{error}</p>}
      {report && <section className="panel report-panel">
        <p className="muted">{report.date_from} — {report.date_to}</p>
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Date</th><th>Voucher</th><th>Type</th><th>Party</th><th>Supply</th><th className="align-right">Taxable</th><th className="align-right">CGST</th><th className="align-right">SGST</th><th className="align-right">IGST</th><th className="align-right">Tax</th><th className="align-right">Gross</th></tr></thead>
          <tbody>{report.rows.map((row) => <tr key={row.voucher_id}><td>{row.voucher_date}</td><td className="mono">{row.voucher_number}</td><td>{row.voucher_type.replaceAll("_", " ")}</td><td>{row.party_name ?? "—"}</td><td>{row.supply_type ?? "Legacy"}</td><td className="align-right">{money(row.taxable_value)}</td><td className="align-right">{money(row.cgst_amount)}</td><td className="align-right">{money(row.sgst_amount)}</td><td className="align-right">{money(row.igst_amount)}</td><td className="align-right">{money(row.total_tax)}</td><td className="align-right">{money(row.gross_total)}</td></tr>)}</tbody>
          <tfoot><tr><th colSpan={5}>Net totals</th><th className="align-right">{money(report.totals.total_taxable)}</th><th className="align-right">{money(report.totals.total_cgst)}</th><th className="align-right">{money(report.totals.total_sgst)}</th><th className="align-right">{money(report.totals.total_igst)}</th><th className="align-right">{money(report.totals.total_tax)}</th><th className="align-right">{money(report.totals.total_gross)}</th></tr></tfoot>
        </table></div>
      </section>}
    </div>
  );
}
