"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { api, convertSalesDocument, getSalesDocument, transitionSalesDocumentStatus, updateDraftSalesDocument } from "@/lib/api";
import { money } from "@/lib/format";
import type { Ledger, SalesDocument, SalesDocumentLine, StockItem } from "@/lib/types";

export default function SalesDocumentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [doc, setDoc] = useState<SalesDocument | null>(null);
  const [lines, setLines] = useState<SalesDocumentLine[]>([]);
  const [items, setItems] = useState<StockItem[]>([]);
  const [ledgers, setLedgers] = useState<Ledger[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [date, setDate] = useState("");

  const load = useCallback(async () => {
    try {
      const [detail, itemRows, ledgerRows] = await Promise.all([
        getSalesDocument(id), api<StockItem[]>("/masters/items"), api<Ledger[]>("/masters/ledgers"),
      ]);
      setDoc(detail.document); setLines(detail.lines); setItems(itemRows); setLedgers(ledgerRows);
      setDate(detail.document.document_date);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load document."); }
  }, [id]);
  useEffect(() => {
    void Promise.all([
      getSalesDocument(id),
      api<StockItem[]>("/masters/items"),
      api<Ledger[]>("/masters/ledgers"),
    ]).then(([detail, itemRows, ledgerRows]) => {
      setDoc(detail.document);
      setLines(detail.lines);
      setItems(itemRows);
      setLedgers(ledgerRows);
      setDate(detail.document.document_date);
    }).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Could not load document."));
  }, [id]);

  async function status(next: SalesDocument["status"]) {
    setError("");
    try { await transitionSalesDocumentStatus(id, next); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Could not change status."); }
  }
  async function saveDraft(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      await updateDraftSalesDocument(id, {
        notes: String(form.get("notes")) || null,
        items: lines.map((line) => ({
          item_id: line.item_id, quantity: line.quantity, rate: line.rate, tax_percent: line.tax_percent,
        })),
      });
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not save draft."); }
    finally { setBusy(false); }
  }
  async function convert() {
    setBusy(true); setError("");
    try {
      const voucher = await convertSalesDocument(id, date);
      router.push(`/vouchers/${voucher.id}`);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Conversion failed."); }
    finally { setBusy(false); }
  }
  if (!doc) return <div className="page-stack"><Link className="text-link" href="/sales-documents">← Sales documents</Link>{error ? <p className="form-error">{error}</p> : <div className="loading-screen">Loading document…</div>}</div>;
  const itemName = (itemId: string) => items.find((item) => item.id === itemId)?.name ?? itemId;
  const partyName = ledgers.find((ledger) => ledger.id === doc.party_ledger_id)?.name ?? doc.party_ledger_id;
  const preview = lines.reduce((totals, line) => {
    const taxable = Number(line.quantity) * Number(line.rate);
    const tax = Math.round(taxable * Number(line.tax_percent) * 100) / 10000;
    const cgst = doc.supply_type === "INTRA_STATE" ? Math.round(tax * 50) / 100 : 0;
    const sgst = doc.supply_type === "INTRA_STATE" ? tax - cgst : 0;
    const igst = doc.supply_type === "INTER_STATE" ? tax : 0;
    return {
      taxable: totals.taxable + taxable,
      cgst: totals.cgst + cgst,
      sgst: totals.sgst + sgst,
      igst: totals.igst + igst,
    };
  }, { taxable: 0, cgst: 0, sgst: 0, igst: 0 });
  return <div className="page-stack">
    <div className="page-heading"><div><Link className="text-link" href="/sales-documents">← Sales documents</Link><p className="eyebrow">NON-POSTING · {doc.document_type}</p><h1 className="mono">{doc.document_number}</h1><p className="muted">{partyName} · {doc.document_date}</p></div><span className="status-badge">{doc.status}</span></div>
    <section className="kpi-grid"><article className="kpi-card accent-blue"><span className="kpi-label">Taxable</span><strong className="kpi-value">{money(doc.taxable_total)}</strong></article><article className="kpi-card accent-violet"><span className="kpi-label">GST</span><strong className="kpi-value">{money(doc.tax_total)}</strong><span className="kpi-detail">CGST {money(doc.cgst_total)} · SGST {money(doc.sgst_total)} · IGST {money(doc.igst_total)}</span></article><article className="kpi-card accent-green"><span className="kpi-label">Gross total</span><strong className="kpi-value">{money(doc.gross_total)}</strong></article></section>
    {error && <p className="form-error" role="alert">{error}</p>}
    <section className="panel report-panel"><div className="section-heading"><div><p className="eyebrow">COMMERCIAL LINES</p><h2>Items</h2></div></div><div className="table-scroll"><table className="data-table"><thead><tr><th>Item</th><th className="align-right">Qty</th><th className="align-right">Rate</th><th className="align-right">Taxable</th><th className="align-right">GST</th><th className="align-right">Total</th></tr></thead><tbody>{lines.map((line) => <tr key={line.id ?? line.item_id}><td>{itemName(line.item_id)}</td><td className="align-right">{line.quantity}</td><td className="align-right">{money(line.rate)}</td><td className="align-right">{money(line.taxable_amount)}</td><td className="align-right">{money(line.tax_amount)}</td><td className="align-right">{money(line.line_total)}</td></tr>)}</tbody></table></div></section>
    {doc.status === "DRAFT" && <section className="panel"><p className="eyebrow">EDITABLE DRAFT</p><h2>Update line items</h2><form onSubmit={(e) => void saveDraft(e)} className="form-stack">{lines.map((line, index) => <div className="form-row" key={`${line.item_id}-${index}`}><label className="field"><span>Item</span><select value={line.item_id} onChange={(e) => setLines((old) => old.map((row, i) => i === index ? { ...row, item_id: e.target.value } : row))}>{items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label className="field"><span>Quantity</span><input type="number" min="0.0001" step="0.0001" value={line.quantity} onChange={(e) => setLines((old) => old.map((row, i) => i === index ? { ...row, quantity: e.target.value } : row))} /></label><label className="field"><span>Rate</span><input type="number" min="0" step="0.0001" value={line.rate} onChange={(e) => setLines((old) => old.map((row, i) => i === index ? { ...row, rate: e.target.value } : row))} /></label><label className="field"><span>Tax %</span><input type="number" min="0" step="0.0001" value={line.tax_percent} onChange={(e) => setLines((old) => old.map((row, i) => i === index ? { ...row, tax_percent: e.target.value } : row))} /></label><button className="text-button" type="button" onClick={() => setLines((old) => old.filter((_, i) => i !== index))}>Remove</button></div>)}<button className="button button-secondary" type="button" onClick={() => items[0] && setLines((old) => [...old, { item_id: items[0].id, quantity: "1", rate: items[0].selling_price, tax_percent: items[0].tax_percent, taxable_amount: "0", cgst_amount: "0", sgst_amount: "0", igst_amount: "0", tax_amount: "0", line_total: "0" }])}>Add item line</button><p className="form-hint">Live preview · taxable {money(preview.taxable)} · CGST {money(preview.cgst)} · SGST {money(preview.sgst)} · IGST {money(preview.igst)}</p><label className="field"><span>Notes</span><input name="notes" defaultValue={doc.notes ?? ""} /></label><button className="button button-primary" disabled={busy || lines.length === 0}>Save draft and recalculate GST</button></form></section>}
    <section className="panel"><p className="eyebrow">WORKFLOW</p><div className="form-row">{doc.status === "DRAFT" && <><button className="button button-secondary" onClick={() => void status("SENT")}>Send</button><button className="button button-secondary" onClick={() => void status("CANCELLED")}>Cancel</button></>}{doc.status === "SENT" && <><button className="button button-secondary" onClick={() => void status("APPROVED")}>Approve</button><button className="button button-secondary" onClick={() => void status("CANCELLED")}>Cancel</button></>}{doc.status === "APPROVED" && <><button className="button button-secondary" onClick={() => void status("CANCELLED")}>Cancel</button><label className="field"><span>Invoice date</span><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label><button className="button button-primary" disabled={busy} onClick={() => void convert()}>{busy ? "Converting…" : "Convert to Sales Invoice"}</button></>}{doc.converted_voucher_id && <Link className="button button-primary" href={`/vouchers/${doc.converted_voucher_id}`}>Open Sales Invoice →</Link>}</div><p className="form-hint">Only conversion posts accounting entries and consumes FIFO stock.</p></section>
  </div>;
}
