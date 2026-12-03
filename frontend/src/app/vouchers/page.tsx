"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";
import { money } from "@/lib/format";
import type { Voucher, VoucherType } from "@/lib/types";

const voucherTypes: { value: VoucherType | ""; label: string }[] = [
  { value: "", label: "All types" },
  { value: "SALES", label: "Sales" },
  { value: "PURCHASE", label: "Purchase" },
  { value: "PAYMENT", label: "Payment" },
  { value: "RECEIPT", label: "Receipt" },
  { value: "CONTRA", label: "Contra" },
  { value: "JOURNAL", label: "Journal" },
  { value: "CREDIT_NOTE", label: "Credit note" },
  { value: "DEBIT_NOTE", label: "Debit note" },
];

export default function VouchersPage() {
  const [vouchers, setVouchers] = useState<Voucher[]>([]);
  const [voucherType, setVoucherType] = useState<VoucherType | "">("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError("");
    setBusy(true);
    const query = new URLSearchParams({ include_reversed: "true" });
    if (voucherType) query.set("voucher_type", voucherType);
    if (dateFrom) query.set("date_from", dateFrom);
    if (dateTo) query.set("date_to", dateTo);
    try {
      setVouchers(await api<Voucher[]>(`/vouchers?${query.toString()}`));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load vouchers.");
    } finally {
      setBusy(false);
    }
  }, [dateFrom, dateTo, voucherType]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <p className="eyebrow">TRANSACTION REGISTER</p>
          <h1>Vouchers</h1>
          <p className="muted">Posted entries are immutable; use notes or reversals to correct them.</p>
        </div>
        <Link className="button button-primary" href="/vouchers/new?type=SALES">+ New voucher</Link>
      </div>
      <section className="panel filter-panel">
        <label className="field"><span>Voucher type</span><select onChange={(event) => setVoucherType(event.target.value as VoucherType | "")} value={voucherType}>{voucherTypes.map((type) => <option key={type.value} value={type.value}>{type.label}</option>)}</select></label>
        <label className="field"><span>From</span><input onChange={(event) => setDateFrom(event.target.value)} type="date" value={dateFrom} /></label>
        <label className="field"><span>To</span><input onChange={(event) => setDateTo(event.target.value)} type="date" value={dateTo} /></label>
        <button className="button button-secondary" disabled={busy} onClick={() => void load()}>{busy ? "Loading…" : "Filter"}</button>
      </section>
      {error && <p className="form-error" role="alert">{error}</p>}
      <section className="panel report-panel">
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th>Voucher no.</th><th>Type</th><th>Date</th><th>Party ID</th><th>Narration</th><th className="align-right">Amount</th><th>Status</th></tr></thead>
            <tbody>{vouchers.map((voucher) => (
              <tr key={voucher.id}>
                <td className="mono"><Link className="table-link" href={`/vouchers/${voucher.id}`}>{voucher.voucher_number}</Link></td>
                <td>{voucher.voucher_type.replaceAll("_", " ")}</td>
                <td>{voucher.voucher_date}</td>
                <td className="mono">{voucher.party_ledger_id?.slice(0, 8) ?? "—"}</td>
                <td>{voucher.narration ?? "—"}</td>
                <td className="align-right">{money(voucher.total_amount)}</td>
                <td><span className={voucher.is_reversed ? "status-badge muted-badge" : "status-badge"}>{voucher.is_reversed ? "Reversed" : "Posted"}</span></td>
              </tr>
            ))}</tbody>
          </table>
          {!vouchers.length && <p className="empty-note">{busy ? "Loading vouchers…" : "No vouchers match these filters."}</p>}
        </div>
      </section>
    </div>
  );
}
