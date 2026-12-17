"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { downloadExcelReport, getGstSummary } from "@/lib/api";
import { money } from "@/lib/format";
import type { GstSummary } from "@/lib/types";

export default function GstSummaryPage() {
  const [report, setReport] = useState<GstSummary | null>(null);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [error, setError] = useState("");
  async function load() {
    setError("");
    try { setReport(await getGstSummary({ date_from: dateFrom, date_to: dateTo })); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load GST summary."); }
  }
  useEffect(() => {
    void getGstSummary().then(setReport).catch((cause: unknown) =>
      setError(cause instanceof Error ? cause.message : "Could not load GST summary."),
    );
  }, []);
  return <div className="page-stack">
    <div className="page-heading"><div><p className="eyebrow">GST COMPLIANCE</p><h1>Tax Summary / ITC</h1><p className="muted">Output tax less input tax credit for each GST head.</p></div><button className="button button-secondary" disabled={!report} onClick={() => void downloadExcelReport("gst-summary", undefined, { date_from: report?.date_from ?? "", date_to: report?.date_to ?? "" })}>Export Excel</button></div>
    <Link className="text-link" href="/reports/gst-register">← GST Register</Link>
    <section className="panel filter-panel"><div className="form-row"><label className="field"><span>From</span><input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} /></label><label className="field"><span>To</span><input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} /></label><button className="button button-primary" onClick={() => void load()}>Apply filters</button></div></section>
    {error && <p className="form-error" role="alert">{error}</p>}
    {report && <><section className="kpi-grid"><article className="kpi-card accent-blue"><span className="kpi-label">Output tax</span><strong className="kpi-value">{money(report.total_output_tax)}</strong><span className="kpi-detail">Sales less credit notes</span></article><article className="kpi-card accent-green"><span className="kpi-label">Input tax credit</span><strong className="kpi-value">{money(report.total_input_tax)}</strong><span className="kpi-detail">Purchases less debit notes</span></article><article className="kpi-card accent-amber"><span className="kpi-label">Net payable</span><strong className="kpi-value">{money(report.total_net_payable)}</strong><span className="kpi-detail">Negative balance is credit</span></article></section>
      <section className="panel report-panel"><p className="muted">{report.date_from} — {report.date_to}</p><div className="table-scroll"><table className="data-table"><thead><tr><th>Tax head</th><th className="align-right">Output Tax</th><th className="align-right">Input Tax Credit</th><th className="align-right">Net Payable</th></tr></thead><tbody>{report.heads.map((head) => <tr key={head.tax_head}><td><strong>{head.tax_head}</strong></td><td className="align-right">{money(head.output_tax)}</td><td className="align-right">{money(head.input_tax)}</td><td className="align-right">{money(head.net_payable)}</td></tr>)}</tbody><tfoot><tr><th>Total</th><th className="align-right">{money(report.total_output_tax)}</th><th className="align-right">{money(report.total_input_tax)}</th><th className="align-right">{money(report.total_net_payable)}</th></tr></tfoot></table></div></section></>}
  </div>;
}
