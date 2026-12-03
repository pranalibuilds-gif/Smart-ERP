"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState, type FormEvent } from "react";

import { KeyboardForm } from "@/components/KeyboardForm";
import { useAuthCompany } from "@/context/AuthCompanyContext";
import { api } from "@/lib/api";
import { money, quantity, todayForCompany } from "@/lib/format";
import type { Ledger, StockItem, Voucher, VoucherType } from "@/lib/types";

type ItemLine = {
  item_id: string;
  quantity: string;
  rate: string;
  tax_percent: string;
};

type AccountingLine = {
  ledger_id: string;
  side: "debit" | "credit";
  amount: string;
};

const validTypes: VoucherType[] = [
  "SALES", "PURCHASE", "PAYMENT", "RECEIPT", "CONTRA", "JOURNAL",
];

export function VoucherEntry() {
  const params = useSearchParams();
  const requestedType = params.get("type")?.toUpperCase();
  const type =
    validTypes.find((candidate) => candidate === requestedType) ?? "SALES";
  const { activeCompany } = useAuthCompany();
  const router = useRouter();
  const [ledgers, setLedgers] = useState<Ledger[]>([]);
  const [items, setItems] = useState<StockItem[]>([]);
  const [date, setDate] = useState(() =>
    todayForCompany(activeCompany?.fy_start, activeCompany?.fy_end),
  );
  const [partyLedgerId, setPartyLedgerId] = useState("");
  const [accountLedgerId, setAccountLedgerId] = useState("");
  const [taxLedgerId, setTaxLedgerId] = useState("");
  const [lines, setLines] = useState<ItemLine[]>([
    { item_id: "", quantity: "1", rate: "0", tax_percent: "0" },
  ]);
  const [accountingLines, setAccountingLines] = useState<AccountingLine[]>([
    { ledger_id: "", side: "debit", amount: "0" },
    { ledger_id: "", side: "credit", amount: "0" },
  ]);
  const [narration, setNarration] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void Promise.all([
      api<Ledger[]>("/masters/ledgers"),
      api<StockItem[]>("/masters/items"),
    ])
      .then(([ledgerRows, itemRows]) => {
        setLedgers(ledgerRows);
        setItems(itemRows);
        if (ledgerRows.length >= 2) {
          setPartyLedgerId(ledgerRows[0].id);
          setAccountLedgerId(ledgerRows[1].id);
          setAccountingLines([
            { ledger_id: ledgerRows[0].id, side: "debit", amount: "0" },
            { ledger_id: ledgerRows[1].id, side: "credit", amount: "0" },
          ]);
        }
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load entry options.");
      });
  }, []);

  const itemTotals = useMemo(
    () =>
      lines.map((line) => {
        const net = Number(line.quantity || 0) * Number(line.rate || 0);
        const tax = net * Number(line.tax_percent || 0) / 100;
        return { net, tax, gross: net + tax };
      }),
    [lines],
  );
  const totalGross = itemTotals.reduce((total, row) => total + row.gross, 0);
  const debitTotal = accountingLines.reduce(
    (total, line) => total + (line.side === "debit" ? Number(line.amount || 0) : 0),
    0,
  );
  const creditTotal = accountingLines.reduce(
    (total, line) => total + (line.side === "credit" ? Number(line.amount || 0) : 0),
    0,
  );
  const isItemVoucher = type === "SALES" || type === "PURCHASE";

  function chooseItem(index: number, itemId: string) {
    const item = items.find((row) => row.id === itemId);
    setLines((current) =>
      current.map((line, lineIndex) =>
        lineIndex === index
          ? {
              ...line,
              item_id: itemId,
              rate: item
                ? type === "SALES"
                  ? item.selling_price
                  : item.purchase_price
                : "0",
              tax_percent: item?.tax_percent ?? "0",
            }
          : line,
      ),
    );
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    let payload: object;
    let endpoint: string;
    if (isItemVoucher) {
      endpoint = type === "SALES" ? "/vouchers/sales" : "/vouchers/purchases";
      payload = {
        voucher_date: date,
        party_ledger_id: partyLedgerId,
        account_ledger_id: accountLedgerId,
        tax_ledger_id: taxLedgerId || null,
        narration: narration || null,
        items: lines.map((line) => ({
          item_id: line.item_id,
          quantity: line.quantity,
          rate: line.rate,
          tax_percent: line.tax_percent,
        })),
      };
    } else {
      endpoint = "/vouchers/accounting";
      payload = {
        voucher_type: type,
        voucher_date: date,
        narration: narration || null,
        entries: accountingLines.map((line) => ({
          ledger_id: line.ledger_id,
          debit_amount: line.side === "debit" ? line.amount : "0",
          credit_amount: line.side === "credit" ? line.amount : "0",
        })),
      };
    }
    try {
      const voucher = await api<Voucher>(endpoint, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      router.push(`/vouchers/${voucher.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not post voucher.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <p className="eyebrow">VOUCHER ENTRY · CTRL+S TO POST</p>
          <h1>New voucher</h1>
          <p className="muted">Entries post atomically and cannot be edited after posting.</p>
        </div>
        <Link className="button button-secondary" href="/vouchers">Voucher register</Link>
      </div>
      <section className="panel voucher-type-panel">
        <label className="field"><span>Voucher type</span><select onChange={(event) => router.replace(`/vouchers/new?type=${event.target.value}`)} value={type}>
          <option value="SALES">Sales invoice · F8</option><option value="PURCHASE">Purchase bill · F9</option>
          <option value="PAYMENT">Payment · F5</option><option value="RECEIPT">Receipt · F6</option>
          <option value="JOURNAL">Journal · F7</option><option value="CONTRA">Contra</option>
        </select></label>
        <label className="field"><span>Voucher date</span><input onChange={(event) => setDate(event.target.value)} type="date" value={date} /></label>
      </section>
      <KeyboardForm className="page-stack" onSubmit={submit}>
        {isItemVoucher ? (
          <section className="panel voucher-form-panel">
            <div className="form-row">
              <label className="field"><span>{type === "SALES" ? "Customer ledger" : "Supplier ledger"}</span><select onChange={(event) => setPartyLedgerId(event.target.value)} required value={partyLedgerId}><option value="">Select ledger</option>{ledgers.map((ledger) => <option key={ledger.id} value={ledger.id}>{ledger.name} · {ledger.group_name}</option>)}</select></label>
              <label className="field"><span>{type === "SALES" ? "Sales account" : "Purchase account"}</span><select onChange={(event) => setAccountLedgerId(event.target.value)} required value={accountLedgerId}><option value="">Select account</option>{ledgers.map((ledger) => <option key={ledger.id} value={ledger.id}>{ledger.name} · {ledger.nature}</option>)}</select></label>
              <label className="field"><span>Tax ledger (optional)</span><select onChange={(event) => setTaxLedgerId(event.target.value)} value={taxLedgerId}><option value="">No tax ledger</option>{ledgers.map((ledger) => <option key={ledger.id} value={ledger.id}>{ledger.name}</option>)}</select></label>
            </div>
            <div className="section-heading line-heading"><div><p className="eyebrow">ITEM LINES</p><h2>Invoice details</h2></div><button className="button button-secondary button-small" onClick={() => setLines((rows) => [...rows, { item_id: "", quantity: "1", rate: "0", tax_percent: "0" }])} type="button">+ Add line</button></div>
            <div className="table-scroll">
              <table className="data-table entry-table">
                <thead><tr><th>Item</th><th>Quantity</th><th>Rate</th><th>Tax %</th><th className="align-right">Line total</th><th /></tr></thead>
                <tbody>{lines.map((line, index) => (
                  <tr key={index}>
                    <td><select aria-label="Stock item" onChange={(event) => chooseItem(index, event.target.value)} required value={line.item_id}><option value="">Select item</option>{items.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.sku} · stock {quantity(item.current_stock)}</option>)}</select></td>
                    <td><input aria-label="Quantity" min="0.0001" onChange={(event) => setLines((rows) => rows.map((row, i) => i === index ? { ...row, quantity: event.target.value } : row))} required step="0.0001" type="number" value={line.quantity} /></td>
                    <td><input aria-label="Rate" min="0" onChange={(event) => setLines((rows) => rows.map((row, i) => i === index ? { ...row, rate: event.target.value } : row))} required step="0.0001" type="number" value={line.rate} /></td>
                    <td><input aria-label="Tax percent" min="0" onChange={(event) => setLines((rows) => rows.map((row, i) => i === index ? { ...row, tax_percent: event.target.value } : row))} step="0.0001" type="number" value={line.tax_percent} /></td>
                    <td className="align-right mono">{money(itemTotals[index]?.gross)}</td>
                    <td><button aria-label="Remove item line" className="icon-button" disabled={lines.length === 1} onClick={() => setLines((rows) => rows.filter((_, i) => i !== index))} type="button">×</button></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            <label className="field narration-field"><span>Narration</span><textarea onChange={(event) => setNarration(event.target.value)} rows={2} value={narration} /></label>
            <div className="voucher-total"><span>Invoice total preview</span><strong>{money(totalGross)}</strong></div>
            {items.length === 0 && <p className="form-hint">Create stock items in Masters before posting inventory vouchers.</p>}
          </section>
        ) : (
          <section className="panel voucher-form-panel">
            <div className="section-heading line-heading"><div><p className="eyebrow">ACCOUNTING ENTRIES</p><h2>Debit and credit lines</h2></div><button className="button button-secondary button-small" onClick={() => setAccountingLines((rows) => [...rows, { ledger_id: "", side: "debit", amount: "0" }])} type="button">+ Add line</button></div>
            <div className="table-scroll"><table className="data-table entry-table">
              <thead><tr><th>Ledger</th><th>Side</th><th>Amount</th><th /></tr></thead>
              <tbody>{accountingLines.map((line, index) => (
                <tr key={index}>
                  <td><select aria-label="Ledger" onChange={(event) => setAccountingLines((rows) => rows.map((row, i) => i === index ? { ...row, ledger_id: event.target.value } : row))} required value={line.ledger_id}><option value="">Select ledger</option>{ledgers.map((ledger) => <option key={ledger.id} value={ledger.id}>{ledger.name} · {ledger.group_name}</option>)}</select></td>
                  <td><select aria-label="Debit or credit" onChange={(event) => setAccountingLines((rows) => rows.map((row, i) => i === index ? { ...row, side: event.target.value as "debit" | "credit" } : row))} value={line.side}><option value="debit">Debit</option><option value="credit">Credit</option></select></td>
                  <td><input aria-label="Amount" min="0.0001" onChange={(event) => setAccountingLines((rows) => rows.map((row, i) => i === index ? { ...row, amount: event.target.value } : row))} required step="0.0001" type="number" value={line.amount} /></td>
                  <td><button aria-label="Remove entry" className="icon-button" disabled={accountingLines.length <= 2} onClick={() => setAccountingLines((rows) => rows.filter((_, i) => i !== index))} type="button">×</button></td>
                </tr>
              ))}</tbody>
            </table></div>
            <label className="field narration-field"><span>Narration</span><textarea onChange={(event) => setNarration(event.target.value)} rows={2} value={narration} /></label>
            <div className={Math.abs(debitTotal - creditTotal) < 0.005 ? "balance-indicator balanced" : "balance-indicator"}>
              <span>Debit <strong>{money(debitTotal)}</strong></span><span>Credit <strong>{money(creditTotal)}</strong></span>
              <strong>{Math.abs(debitTotal - creditTotal) < 0.005 ? "Balanced ✓" : "Difference " + money(Math.abs(debitTotal - creditTotal))}</strong>
            </div>
          </section>
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="form-actions">
          <Link className="button button-secondary" href="/vouchers">Cancel</Link>
          <button className="button button-primary" disabled={busy || (isItemVoucher ? items.length === 0 : Math.abs(debitTotal - creditTotal) >= 0.005)}>
            {busy ? "Posting…" : "Post voucher · Ctrl+S"}
          </button>
        </div>
      </KeyboardForm>
    </div>
  );
}
