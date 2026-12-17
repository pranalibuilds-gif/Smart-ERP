"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { KeyboardForm } from "@/components/KeyboardForm";
import { api, createSalesDocument, listSalesDocuments } from "@/lib/api";
import { money } from "@/lib/format";
import type { AccountGroup, Ledger, SalesDocument, StockItem } from "@/lib/types";

export default function SalesDocumentsPage() {
  const router = useRouter();
  const [documents, setDocuments] = useState<SalesDocument[]>([]);
  const [ledgers, setLedgers] = useState<Ledger[]>([]);
  const [groups, setGroups] = useState<AccountGroup[]>([]);
  const [items, setItems] = useState<StockItem[]>([]);
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void Promise.all([api<Ledger[]>("/masters/ledgers"), api<AccountGroup[]>("/masters/groups"), api<StockItem[]>("/masters/items")])
      .then(([l, g, i]) => { setLedgers(l); setGroups(g); setItems(i); })
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Could not load masters."));
  }, []);
  useEffect(() => {
    void listSalesDocuments({ document_type: typeFilter, status: statusFilter })
      .then(setDocuments)
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Could not load sales documents."));
  }, [statusFilter, typeFilter]);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    const form = new FormData(event.currentTarget);
    const documentType = String(form.get("document_type"));
    if (documentType !== "QUOTATION" && documentType !== "ESTIMATE" && documentType !== "PROFORMA") {
      setError("Select a valid sales document type.");
      setBusy(false);
      return;
    }
    try {
      const doc = await createSalesDocument({
        document_type: documentType,
        document_date: String(form.get("document_date")),
        valid_until: String(form.get("valid_until")) || null,
        party_ledger_id: String(form.get("party_ledger_id")),
        sales_ledger_id: String(form.get("sales_ledger_id")),
        notes: String(form.get("notes")) || null,
        items: [{ item_id: String(form.get("item_id")), quantity: String(form.get("quantity")), rate: String(form.get("rate")), tax_percent: String(form.get("tax_percent")) || null }],
      });
      router.push(`/sales-documents/${doc.id}`);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create document."); }
    finally { setBusy(false); }
  }
  const debtors = ledgers.filter((ledger) => groups.some((group) => group.id === ledger.group_id && group.name === "Sundry Debtors"));
  const salesLedgers = ledgers.filter((ledger) => groups.some((group) => group.id === ledger.group_id && group.nature === "INCOME"));

  return <div className="page-stack">
    <div className="page-heading"><div><p className="eyebrow">PRE-BILLING · NON-POSTING DRAFTS</p><h1>Sales documents</h1><p className="muted">Quotations, estimates and proforma invoices do not affect books or stock until conversion.</p></div></div>
    {error && <p className="form-error" role="alert">{error}</p>}
    <section className="panel"><div className="section-heading"><div><p className="eyebrow">REGISTER</p><h2>Documents</h2></div><div className="form-row"><select aria-label="Filter by document type" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}><option value="">All types</option><option>QUOTATION</option><option>ESTIMATE</option><option>PROFORMA</option></select><select aria-label="Filter by status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}><option value="">All statuses</option>{["DRAFT","SENT","APPROVED","CONVERTED","EXPIRED","CANCELLED"].map((status) => <option key={status}>{status}</option>)}</select></div></div><div className="table-scroll"><table className="data-table"><thead><tr><th>Number</th><th>Type</th><th>Date</th><th>Valid until</th><th>Status</th><th className="align-right">Gross</th><th /></tr></thead><tbody>{documents.map((doc) => <tr key={doc.id}><td className="mono">{doc.document_number}</td><td>{doc.document_type}</td><td>{doc.document_date}</td><td>{doc.valid_until ?? "—"}</td><td><span className="status-badge">{doc.status}</span></td><td className="align-right">{money(doc.gross_total)}</td><td><Link className="table-link" href={`/sales-documents/${doc.id}`}>Open →</Link></td></tr>)}</tbody></table></div></section>
    <section className="panel"><p className="eyebrow">NEW DRAFT</p><h2>Create a quotation / estimate / proforma</h2><p className="form-hint">Add the first item here. More line editing is available on the draft detail screen.</p>
      <KeyboardForm className="form-stack" onSubmit={submit}>
        <div className="form-row"><label className="field"><span>Document type</span><select name="document_type"><option>QUOTATION</option><option>ESTIMATE</option><option>PROFORMA</option></select></label><label className="field"><span>Date</span><input name="document_date" type="date" required /></label><label className="field"><span>Valid until</span><input name="valid_until" type="date" /></label></div>
        <div className="form-row"><label className="field"><span>Customer</span><select name="party_ledger_id" required><option value="">Select customer</option>{debtors.map((ledger) => <option key={ledger.id} value={ledger.id}>{ledger.name}</option>)}</select></label><label className="field"><span>Sales ledger</span><select name="sales_ledger_id" required><option value="">Select sales ledger</option>{salesLedgers.map((ledger) => <option key={ledger.id} value={ledger.id}>{ledger.name}</option>)}</select></label></div>
        <div className="form-row"><label className="field"><span>Item</span><select name="item_id" required><option value="">Select item</option>{items.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.sku}</option>)}</select></label><label className="field"><span>Quantity</span><input defaultValue="1" min="0.0001" name="quantity" step="0.0001" type="number" required /></label><label className="field"><span>Rate</span><input defaultValue="0" min="0" name="rate" step="0.0001" type="number" required /></label><label className="field"><span>Tax %</span><input defaultValue="0" min="0" name="tax_percent" step="0.0001" type="number" /></label></div>
        <label className="field"><span>Notes</span><input name="notes" maxLength={255} /></label>
        <button className="button button-primary" disabled={busy}>{busy ? "Creating…" : "Create non-posting draft"}</button>
      </KeyboardForm>
    </section>
  </div>;
}
