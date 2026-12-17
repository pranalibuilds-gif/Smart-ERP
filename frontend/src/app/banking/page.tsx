"use client";

import { useCallback, useEffect, useState } from "react";

import {
  api,
  createCheque,
  getBrsSummary,
  ignoreStatementLine,
  importBankStatementCsv,
  listBankStatements,
  listCheques,
  matchStatementLine,
  unmatchStatementLine,
  updateChequeStatus,
} from "@/lib/api";
import { money } from "@/lib/format";
import type { BankStatementLine, BrsSummary, Cheque, Ledger, Voucher, VoucherEntry } from "@/lib/types";

type Tab = "reconciliation" | "cheques";

export default function BankingPage() {
  const [tab, setTab] = useState<Tab>("reconciliation");
  const [ledgers, setLedgers] = useState<Ledger[]>([]);
  const [bankId, setBankId] = useState("");
  const [statements, setStatements] = useState<BankStatementLine[]>([]);
  const [cheques, setCheques] = useState<Cheque[]>([]);
  const [summary, setSummary] = useState<BrsSummary | null>(null);
  const [bookEntries, setBookEntries] = useState<
    (VoucherEntry & { voucher_number: string; voucher_date: string })[]
  >([]);
  const [pdcOnly, setPdcOnly] = useState(false);
  const [entryId, setEntryId] = useState<Record<string, string>>({});
  const [bounceReasons, setBounceReasons] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    if (!bankId) return;
    setError("");
    try {
      if (tab === "reconciliation") {
        const [lines, brs] = await Promise.all([
          listBankStatements({ bank_ledger_id: bankId }),
          getBrsSummary(bankId),
        ]);
        setStatements(lines);
        setSummary(brs);
      } else {
        setCheques(await listCheques({ bank_ledger_id: bankId, is_pdc: pdcOnly }));
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load banking data.");
    }
  }, [bankId, pdcOnly, tab]);

  useEffect(() => {
    void api<Ledger[]>("/masters/ledgers").then((rows) => {
      const banks = rows.filter((ledger) => ledger.group_name === "Bank Accounts");
      setLedgers(banks);
      if (banks[0]) setBankId(banks[0].id);
    }).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Could not load bank ledgers."));
  }, []);
  useEffect(() => {
    if (!bankId) return;
    if (tab === "reconciliation") {
      void Promise.all([
        listBankStatements({ bank_ledger_id: bankId }),
        getBrsSummary(bankId),
        api<Voucher[]>("/vouchers?include_reversed=false"),
      ]).then(async ([lines, brs, vouchers]) => {
        setStatements(lines);
        setSummary(brs);
        const details = await Promise.all(
          vouchers.map((voucher) => api<Voucher>(`/vouchers/${voucher.id}`)),
        );
        setBookEntries(
          details.flatMap((voucher) =>
            (voucher.entries ?? [])
              .filter((entry) => entry.ledger_id === bankId)
              .map((entry) => ({
                ...entry,
                voucher_number: voucher.voucher_number,
                voucher_date: voucher.voucher_date,
              })),
          ),
        );
      }).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Could not load banking data."));
    } else {
      void listCheques({ bank_ledger_id: bankId, is_pdc: pdcOnly }).then(setCheques)
        .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Could not load cheques."));
    }
  }, [bankId, pdcOnly, tab]);

  async function importCsv(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file || !bankId) return;
    setError(""); setNotice("");
    try {
      const result = await importBankStatementCsv(bankId, file);
      setNotice(`${result.imported_count} imported; ${result.skipped_duplicate_count} duplicates skipped.`);
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Import failed."); }
    event.target.value = "";
  }

  async function match(line: BankStatementLine) {
    try {
      await matchStatementLine(line.id, entryId[line.id] ?? "");
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not match statement line."); }
  }

  async function createChequeForm(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    try {
      await createCheque({
        bank_ledger_id: bankId,
        cheque_number: String(values.get("cheque_number")),
        cheque_date: String(values.get("cheque_date")),
        amount: String(values.get("amount")),
        cheque_type: String(values.get("cheque_type")) as "ISSUED" | "RECEIVED",
        party_ledger_id: String(values.get("party_ledger_id")) || null,
        notes: String(values.get("notes")) || null,
      });
      form.reset();
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create cheque."); }
  }

  async function chequeTransition(cheque: Cheque, status: Cheque["status"]) {
    try {
      await updateChequeStatus(cheque.id, {
        status,
        event_date: new Date().toISOString().slice(0, 10),
        bounce_reason: bounceReasons[cheque.id],
      });
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not update cheque."); }
  }

  return <div className="page-stack">
    <div className="page-heading"><div><p className="eyebrow">CASH MANAGEMENT</p><h1>Banking &amp; cheques</h1><p className="muted">Reconcile imported statements and track issued / received cheques.</p></div><label className="field"><span>Bank ledger</span><select value={bankId} onChange={(e) => setBankId(e.target.value)}>{ledgers.map((ledger) => <option key={ledger.id} value={ledger.id}>{ledger.name}</option>)}</select></label></div>
    <div className="tabs"><button className={tab === "reconciliation" ? "tab active" : "tab"} onClick={() => setTab("reconciliation")}>Reconciliation</button><button className={tab === "cheques" ? "tab active" : "tab"} onClick={() => setTab("cheques")}>Cheques / PDC</button></div>
    {error && <p className="form-error" role="alert">{error}</p>}{notice && <p className="form-success" role="status">{notice}</p>}
    {tab === "reconciliation" && <>
      {summary && <section className="kpi-grid"><article className="kpi-card accent-blue"><span className="kpi-label">Balance as per books</span><strong className="kpi-value">{money(summary.balance_as_per_books)}</strong></article><article className="kpi-card accent-amber"><span className="kpi-label">Unpresented payments</span><strong className="kpi-value">{money(summary.unpresented_payments)}</strong></article><article className="kpi-card accent-violet"><span className="kpi-label">Uncleared deposits</span><strong className="kpi-value">{money(summary.uncleared_deposits)}</strong></article><article className="kpi-card accent-green"><span className="kpi-label">Reconciled bank balance</span><strong className="kpi-value">{money(summary.reconciled_bank_balance)}</strong><span className="kpi-detail">Statement: {summary.latest_statement_balance ? money(summary.latest_statement_balance) : "not imported"}</span></article></section>}
      <section className="panel"><div className="section-heading"><div><p className="eyebrow">BANK STATEMENT</p><h2>Imported lines</h2></div><label className="button button-primary">Upload CSV<input accept=".csv,text/csv" hidden type="file" onChange={(e) => void importCsv(e)} /></label></div><div className="table-scroll"><table className="data-table"><thead><tr><th>Date</th><th>Description</th><th>Reference</th><th className="align-right">Withdrawal</th><th className="align-right">Deposit</th><th>Status</th><th>Matching</th></tr></thead><tbody>{statements.map((line) => <tr key={line.id}><td>{line.txn_date}</td><td>{line.description}</td><td>{line.reference_no ?? "—"}</td><td className="align-right">{money(line.withdrawal_amount)}</td><td className="align-right">{money(line.deposit_amount)}</td><td><span className={`status-badge ${line.status === "MATCHED" ? "success-badge" : line.status === "IGNORED" ? "muted-badge" : "warning-badge"}`}>{line.status}</span></td><td>{line.status === "MATCHED" ? <button className="text-button" onClick={() => void unmatchStatementLine(line.id).then(load).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Unmatch failed."))}>Unmatch</button> : line.status === "UNMATCHED" ? <div className="form-row"><select aria-label="Matching voucher entry" value={entryId[line.id] ?? ""} onChange={(e) => setEntryId((old) => ({ ...old, [line.id]: e.target.value }))}><option value="">Select book entry</option>{bookEntries.map((entry) => <option key={entry.id} value={entry.id}>{entry.voucher_number} · {entry.voucher_date} · DR {money(entry.debit_amount)} / CR {money(entry.credit_amount)}</option>)}</select><button className="button button-secondary" disabled={!entryId[line.id]} onClick={() => void match(line)}>Match</button><button className="text-button" onClick={() => void ignoreStatementLine(line.id).then(load).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Ignore failed."))}>Ignore</button></div> : <button className="text-button" onClick={() => void unmatchStatementLine(line.id).then(load).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Restore failed."))}>Restore</button>}</td></tr>)}</tbody></table></div></section>
    </>}
    {tab === "cheques" && <>
      <section className="panel"><p className="eyebrow">NEW CHEQUE</p><h2>Register cheque / PDC</h2><form className="form-row" onSubmit={(e) => void createChequeForm(e)}><label className="field"><span>Type</span><select name="cheque_type"><option>RECEIVED</option><option>ISSUED</option></select></label><label className="field"><span>Cheque number</span><input name="cheque_number" required /></label><label className="field"><span>Cheque date</span><input name="cheque_date" type="date" required /></label><label className="field"><span>Amount</span><input name="amount" min="0.0001" step="0.0001" type="number" required /></label><label className="field"><span>Party ledger ID (optional)</span><input name="party_ledger_id" /></label><button className="button button-primary">Create</button></form></section>
      <section className="panel"><div className="section-heading"><div><p className="eyebrow">REGISTER</p><h2>Cheques</h2></div><label><input checked={pdcOnly} onChange={(e) => setPdcOnly(e.target.checked)} type="checkbox" /> Future-dated PDCs only</label></div><div className="table-scroll"><table className="data-table"><thead><tr><th>Cheque</th><th>Date</th><th>Type</th><th className="align-right">Amount</th><th>Status</th><th>Action</th></tr></thead><tbody>{cheques.map((cheque) => <tr key={cheque.id}><td className="mono">{cheque.cheque_number}</td><td>{cheque.cheque_date}</td><td>{cheque.cheque_type}</td><td className="align-right">{money(cheque.amount)}</td><td><span className="status-badge">{cheque.status}</span></td><td>{cheque.status === "PENDING" && <button className="text-button" onClick={() => void chequeTransition(cheque, "DEPOSITED")}>Mark deposited</button>}{cheque.status === "DEPOSITED" && <><button className="text-button" onClick={() => void chequeTransition(cheque, "CLEARED")}>Clear</button><input aria-label="Bounce reason" placeholder="Bounce reason" value={bounceReasons[cheque.id] ?? ""} onChange={(e) => setBounceReasons((old) => ({ ...old, [cheque.id]: e.target.value }))} /><button className="text-button" onClick={() => void chequeTransition(cheque, "BOUNCED")}>Bounce</button></>}{["PENDING", "DEPOSITED", "BOUNCED"].includes(cheque.status) && <button className="text-button" onClick={() => void chequeTransition(cheque, "CANCELLED")}>Cancel</button>}</td></tr>)}</tbody></table></div></section>
    </>}
  </div>;
}
