"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type FormEvent } from "react";

import { KeyboardForm } from "@/components/KeyboardForm";
import { useAuthCompany } from "@/context/AuthCompanyContext";
import { api, downloadPdfInvoice } from "@/lib/api";
import { money, quantity, todayForCompany } from "@/lib/format";
import type { Ledger, StockItem, Voucher } from "@/lib/types";

type NoteLine = { item_id: string; quantity: string };

export default function VoucherDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { user, activeCompany } = useAuthCompany();
  const [voucher, setVoucher] = useState<Voucher | null>(null);
  const [ledgers, setLedgers] = useState<Ledger[]>([]);
  const [items, setItems] = useState<StockItem[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [modal, setModal] = useState<"CREDIT_NOTE" | "DEBIT_NOTE" | "REVERSE" | null>(null);
  const [noteLines, setNoteLines] = useState<NoteLine[]>([]);
  const [reversalDate, setReversalDate] = useState(() =>
    todayForCompany(activeCompany?.fy_start, activeCompany?.fy_end),
  );
  const [reason, setReason] = useState("");

  useEffect(() => {
    void Promise.all([
      api<Voucher>(`/vouchers/${id}`),
      api<Ledger[]>("/masters/ledgers"),
      api<StockItem[]>("/masters/items"),
    ])
      .then(([voucherRow, ledgerRows, itemRows]) => {
        setVoucher(voucherRow);
        setLedgers(ledgerRows);
        setItems(itemRows);
      })
      .catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : "Could not load voucher.");
      });
  }, [id]);

  const ledgerNames = useMemo(
    () => new Map(ledgers.map((ledger) => [ledger.id, ledger.name])),
    [ledgers],
  );
  const itemNames = useMemo(
    () => new Map(items.map((item) => [item.id, item.name])),
    [items],
  );
  const canCreateNote =
    voucher?.voucher_type === "SALES" || voucher?.voucher_type === "PURCHASE";
  const noteType =
    voucher?.voucher_type === "SALES" ? "CREDIT_NOTE" : "DEBIT_NOTE";
  const downloadable =
    voucher?.voucher_type === "SALES" || voucher?.voucher_type === "CREDIT_NOTE";

  function openNote() {
    if (!voucher) return;
    setNoteLines(
      (voucher.items ?? []).map((line) => ({
        item_id: line.item_id,
        quantity: line.quantity,
      })),
    );
    setModal(noteType);
  }

  async function submitNote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!voucher || !modal || modal === "REVERSE") return;
    setError("");
    setBusy(true);
    try {
      const created = await api<Voucher>(
        modal === "CREDIT_NOTE" ? "/vouchers/credit-notes" : "/vouchers/debit-notes",
        {
          method: "POST",
          body: JSON.stringify({
            original_voucher_id: voucher.id,
            voucher_date: reversalDate,
            items: noteLines.map((line) => ({
              item_id: line.item_id,
              quantity: line.quantity,
            })),
          }),
        },
      );
      router.push(`/vouchers/${created.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create note.");
    } finally {
      setBusy(false);
    }
  }

  async function reverseVoucher(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!voucher) return;
    setError("");
    setBusy(true);
    try {
      const reversed = await api<Voucher>(`/vouchers/${voucher.id}/reverse`, {
        method: "POST",
        body: JSON.stringify({ reversal_date: reversalDate, reason: reason || null }),
      });
      router.push(`/vouchers/${reversed.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not reverse voucher.");
    } finally {
      setBusy(false);
    }
  }

  if (!voucher) {
    return (
      <div className="page-stack">
        <Link className="text-link" href="/vouchers">← Back to vouchers</Link>
        {error ? <p className="form-error" role="alert">{error}</p> : <div className="loading-screen">Loading voucher…</div>}
      </div>
    );
  }

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <Link className="text-link" href="/vouchers">← Voucher register</Link>
          <p className="eyebrow">{voucher.voucher_type.replaceAll("_", " ")} · {voucher.voucher_date}</p>
          <h1 className="mono">{voucher.voucher_number}</h1>
          <p className="muted">{voucher.narration ?? "No narration provided."}</p>
        </div>
        <div className="detail-actions">
          {downloadable && <button className="button button-secondary" onClick={() => void downloadPdfInvoice(voucher.id).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Could not download PDF."))}>↓ Download PDF</button>}
          {canCreateNote && !voucher.is_reversed && <button className="button button-secondary" onClick={openNote}>Create {noteType === "CREDIT_NOTE" ? "credit" : "debit"} note</button>}
          {user?.role === "admin" && !voucher.is_reversed && <button className="button button-danger" onClick={() => setModal("REVERSE")}>Reverse voucher</button>}
        </div>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      <section className="panel detail-summary">
        <div><span>Type</span><strong>{voucher.voucher_type.replaceAll("_", " ")}</strong></div>
        <div><span>Date</span><strong>{voucher.voucher_date}</strong></div>
        <div><span>Party ledger</span><strong>{voucher.party_ledger_id ? ledgerNames.get(voucher.party_ledger_id) ?? "—" : "—"}</strong></div>
        <div><span>Total</span><strong>{money(voucher.total_amount)}</strong></div>
        <div><span>Status</span><strong>{voucher.is_reversed ? "Reversed" : "Posted"}</strong></div>
      </section>
      {!!voucher.items?.length && (
        <section className="panel report-panel">
          <div className="section-heading"><div><p className="eyebrow">INVENTORY MOVEMENT</p><h2>Item lines</h2></div></div>
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Item</th><th className="align-right">Quantity</th><th className="align-right">Rate</th><th className="align-right">Taxable</th><th className="align-right">CGST</th><th className="align-right">SGST</th><th className="align-right">IGST</th><th className="align-right">Tax</th><th className="align-right">Line total</th></tr></thead>
            <tbody>{voucher.items.map((line) => <tr key={line.id}><td><strong>{itemNames.get(line.item_id) ?? line.item_id}</strong></td><td className="align-right">{quantity(line.quantity)}</td><td className="align-right">{money(line.rate)}</td><td className="align-right">{money(line.taxable_amount ?? (Number(line.line_total) - Number(line.tax_amount)))}</td><td className="align-right">{line.cgst_amount ? money(line.cgst_amount) : "—"}</td><td className="align-right">{line.sgst_amount ? money(line.sgst_amount) : "—"}</td><td className="align-right">{line.igst_amount ? money(line.igst_amount) : "—"}</td><td className="align-right">{money(line.tax_amount)}</td><td className="align-right">{money(line.line_total)}</td></tr>)}</tbody>
          </table></div>
        </section>
      )}
      {!!voucher.entries?.length && (
        <section className="panel report-panel">
          <div className="section-heading"><div><p className="eyebrow">DOUBLE-ENTRY POSTING</p><h2>Ledger entries</h2></div></div>
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Ledger</th><th className="align-right">Debit</th><th className="align-right">Credit</th></tr></thead>
            <tbody>{voucher.entries.map((entry) => <tr key={entry.id}><td><strong>{ledgerNames.get(entry.ledger_id) ?? entry.ledger_id}</strong></td><td className="align-right">{money(entry.debit_amount)}</td><td className="align-right">{money(entry.credit_amount)}</td></tr>)}</tbody>
          </table></div>
        </section>
      )}
      {voucher.reversed_by_voucher_id && <p className="form-hint">Reversal voucher: <Link className="table-link" href={`/vouchers/${voucher.reversed_by_voucher_id}`}>{voucher.reversed_by_voucher_id}</Link></p>}
      {voucher.original_voucher_id && <p className="form-hint">Original voucher: <Link className="table-link" href={`/vouchers/${voucher.original_voucher_id}`}>{voucher.original_voucher_id}</Link></p>}

      {modal && (
        <div className="modal-backdrop" data-modal="open" role="presentation">
          <section aria-labelledby="modal-heading" aria-modal="true" className="modal-card" role="dialog">
            <button aria-label="Close dialog" className="modal-close" data-close-modal onClick={() => setModal(null)} type="button">×</button>
            {modal === "REVERSE" ? (
              <>
                <p className="eyebrow">IMMUTABLE CORRECTION</p>
                <h2 id="modal-heading">Reverse this voucher?</h2>
                <p className="muted">A new opposite-entry voucher will be posted; the original stays in the audit trail.</p>
                <KeyboardForm className="form-stack" onSubmit={reverseVoucher}>
                  <label className="field"><span>Reversal date</span><input onChange={(event) => setReversalDate(event.target.value)} required type="date" value={reversalDate} /></label>
                  <label className="field"><span>Reason</span><textarea onChange={(event) => setReason(event.target.value)} rows={3} value={reason} /></label>
                  <div className="form-actions"><button className="button button-secondary" onClick={() => setModal(null)} type="button">Cancel</button><button className="button button-danger" disabled={busy}>{busy ? "Reversing…" : "Post reversal"}</button></div>
                </KeyboardForm>
              </>
            ) : (
              <>
                <p className="eyebrow">RETURN DOCUMENT</p>
                <h2 id="modal-heading">Create {modal === "CREDIT_NOTE" ? "credit" : "debit"} note</h2>
                <p className="muted">Enter the quantities being returned. The original voucher remains unchanged.</p>
                <KeyboardForm className="form-stack" onSubmit={submitNote}>
                  <label className="field"><span>Note date</span><input onChange={(event) => setReversalDate(event.target.value)} required type="date" value={reversalDate} /></label>
                  <div className="note-line-list">{noteLines.map((line, index) => {
                    const originalLine = voucher.items?.[index];
                    return <label className="field note-line" key={`${line.item_id}-${index}`}><span>{itemNames.get(line.item_id) ?? line.item_id} · max {quantity(originalLine?.quantity)}</span><input max={originalLine?.quantity} min="0.0001" onChange={(event) => setNoteLines((rows) => rows.map((row, i) => i === index ? { ...row, quantity: event.target.value } : row))} required step="0.0001" type="number" value={line.quantity} /></label>;
                  })}</div>
                  <div className="form-actions"><button className="button button-secondary" onClick={() => setModal(null)} type="button">Cancel</button><button className="button button-primary" disabled={busy || noteLines.length === 0}>{busy ? "Posting…" : "Post note"}</button></div>
                </KeyboardForm>
              </>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
