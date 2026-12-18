"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAuthCompany } from "@/context/AuthCompanyContext";
import { useCompanyRole } from "@/hooks/useCompanyRole";
import {
  api,
  createRecurringTemplate,
  listRecurringTemplates,
  runDueRecurringTemplates,
  runRecurringTemplate,
  updateRecurringTemplate,
} from "@/lib/api";
import { todayForCompany } from "@/lib/format";
import type {
  Ledger,
  RecurringFrequency,
  RecurringTemplate,
  RecurringVoucherPayload,
} from "@/lib/types";

type EntryDraft = { ledger_id: string; side: "debit" | "credit"; amount: string };
const frequencies: RecurringFrequency[] = ["WEEKLY", "MONTHLY", "QUARTERLY", "YEARLY"];
const types: RecurringVoucherPayload["voucher_type"][] = ["PAYMENT", "RECEIPT", "CONTRA", "JOURNAL"];
const blankEntry = (): EntryDraft => ({ ledger_id: "", side: "debit", amount: "" });

export default function RecurringVouchersPage() {
  const { activeCompany } = useAuthCompany();
  const { role, loading: roleLoading } = useCompanyRole();
  const [templates, setTemplates] = useState<RecurringTemplate[]>([]);
  const [ledgers, setLedgers] = useState<Ledger[]>([]);
  const [name, setName] = useState("");
  const [frequency, setFrequency] = useState<RecurringFrequency>("MONTHLY");
  const [voucherType, setVoucherType] = useState<RecurringVoucherPayload["voucher_type"]>("PAYMENT");
  const [startDate, setStartDate] = useState(() => todayForCompany(activeCompany?.fy_start, activeCompany?.fy_end));
  const [endDate, setEndDate] = useState("");
  const [narration, setNarration] = useState("");
  const [entries, setEntries] = useState<EntryDraft[]>([blankEntry(), { ...blankEntry(), side: "credit" }]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const canWrite = role === "OWNER" || role === "ACCOUNTANT";

  const load = useCallback(async () => {
    setError("");
    try {
      const [templateRows, ledgerRows] = await Promise.all([
        listRecurringTemplates(),
        api<Ledger[]>("/masters/ledgers"),
      ]);
      setTemplates(templateRows);
      setLedgers(ledgerRows.filter((ledger) => ledger.is_active));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load recurring templates.");
    }
  }, []);

  useEffect(() => {
    let active = true;
    void Promise.all([
      listRecurringTemplates(),
      api<Ledger[]>("/masters/ledgers"),
    ])
      .then(([templateRows, ledgerRows]) => {
        if (!active) return;
        setTemplates(templateRows);
        setLedgers(ledgerRows.filter((ledger) => ledger.is_active));
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load recurring templates.");
      });
    return () => {
      active = false;
    };
  }, []);

  function resetForm() {
    setName("");
    setFrequency("MONTHLY");
    setVoucherType("PAYMENT");
    setStartDate(todayForCompany(activeCompany?.fy_start, activeCompany?.fy_end));
    setEndDate("");
    setNarration("");
    setEntries([blankEntry(), { ...blankEntry(), side: "credit" }]);
    setEditingId(null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const payload: RecurringVoucherPayload = {
        voucher_type: voucherType,
        narration: narration || null,
        entries: entries.map((entry) => ({
          ledger_id: entry.ledger_id,
          debit_amount: entry.side === "debit" ? entry.amount : "0",
          credit_amount: entry.side === "credit" ? entry.amount : "0",
        })),
      };
      if (editingId) {
        await updateRecurringTemplate(editingId, {
          name,
          frequency,
          end_date: endDate || null,
          payload,
        });
        setNotice("Recurring template updated.");
      } else {
        await createRecurringTemplate({
          name,
          frequency,
          start_date: startDate,
          end_date: endDate || null,
          payload,
        });
        setNotice("Recurring template created.");
      }
      resetForm();
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save recurring template.");
    } finally {
      setBusy(false);
    }
  }

  function edit(template: RecurringTemplate) {
    setEditingId(template.id);
    setName(template.name);
    setFrequency(template.frequency);
    setVoucherType(template.payload.voucher_type);
    setStartDate(template.start_date);
    setEndDate(template.end_date ?? "");
    setNarration(template.payload.narration ?? "");
    setEntries(template.payload.entries.map((entry) => ({
      ledger_id: entry.ledger_id,
      side: Number(entry.debit_amount) > 0 ? "debit" : "credit",
      amount: Number(entry.debit_amount) > 0 ? entry.debit_amount : entry.credit_amount,
    })));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function setStatus(template: RecurringTemplate, status: "ACTIVE" | "PAUSED") {
    setError("");
    try {
      await updateRecurringTemplate(template.id, { status });
      setNotice(`${template.name} ${status === "PAUSED" ? "paused" : "resumed"}.`);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update template.");
    }
  }

  async function runOne(template: RecurringTemplate) {
    setError("");
    setNotice("");
    try {
      const result = await runRecurringTemplate(template.id);
      setNotice(`Posted voucher ${result.template.last_voucher_id ?? result.voucher_id} from ${template.name}.`);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not run template.");
    }
  }

  async function runDue() {
    setError("");
    setNotice("");
    try {
      const result = await runDueRecurringTemplates();
      setNotice(`Posted ${result.results.length} due recurring voucher(s).`);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not run due templates.");
    }
  }

  return (
    <div className="page-stack">
      <div className="page-heading"><div><p className="eyebrow">ACCOUNTING AUTOMATION</p><h1>Recurring vouchers</h1><p className="muted">Review each scheduled posting explicitly; no background scheduler posts without your action.</p></div>{canWrite && <button className="button button-primary" disabled={busy} onClick={() => void runDue()} type="button">Run due templates</button>}</div>
      {error && <p className="form-error" role="alert">{error}</p>}
      {notice && <p className="success-message" role="status">{notice}</p>}
      {canWrite && (
        <section className="panel">
          <div className="section-heading"><div><p className="eyebrow">{editingId ? "EDIT TEMPLATE" : "NEW TEMPLATE"}</p><h2>{editingId ? "Update schedule" : "Create a recurring voucher"}</h2></div>{editingId && <button className="text-button" onClick={resetForm} type="button">Cancel edit</button>}</div>
          <form className="recurring-form" data-hotkey-form onSubmit={(event) => void submit(event)}>
            <div className="form-row">
              <label className="field"><span>Template name</span><input maxLength={120} onChange={(event) => setName(event.target.value)} required value={name} /></label>
              <label className="field"><span>Voucher type</span><select disabled={Boolean(editingId)} onChange={(event) => setVoucherType(event.target.value as RecurringVoucherPayload["voucher_type"])} value={voucherType}>{types.map((type) => <option key={type}>{type}</option>)}</select></label>
              <label className="field"><span>Frequency</span><select onChange={(event) => setFrequency(event.target.value as RecurringFrequency)} value={frequency}>{frequencies.map((item) => <option key={item}>{item}</option>)}</select></label>
              {!editingId && <label className="field"><span>First posting date</span><input onChange={(event) => setStartDate(event.target.value)} required type="date" value={startDate} /></label>}
              <label className="field"><span>End date (optional)</span><input onChange={(event) => setEndDate(event.target.value)} type="date" value={endDate} /></label>
              <label className="field"><span>Narration</span><input onChange={(event) => setNarration(event.target.value)} value={narration} /></label>
            </div>
            <div className="section-heading recurring-lines-heading"><div><p className="eyebrow">JOURNAL ENTRIES</p><h3>Debit and credit lines</h3></div><button className="button button-secondary button-small" onClick={() => setEntries((rows) => [...rows, blankEntry()])} type="button">Add line</button></div>
            <div className="recurring-entry-list">
              {entries.map((entry, index) => <div className="form-row recurring-entry" key={index}>
                <label className="field"><span>Ledger</span><select onChange={(event) => setEntries((rows) => rows.map((row, i) => i === index ? { ...row, ledger_id: event.target.value } : row))} required value={entry.ledger_id}><option value="">Select ledger</option>{ledgers.map((ledger) => <option key={ledger.id} value={ledger.id}>{ledger.name} · {ledger.group_name}</option>)}</select></label>
                <label className="field"><span>Side</span><select onChange={(event) => setEntries((rows) => rows.map((row, i) => i === index ? { ...row, side: event.target.value as EntryDraft["side"] } : row))} value={entry.side}><option value="debit">Debit</option><option value="credit">Credit</option></select></label>
                <label className="field"><span>Amount</span><input min="0.0001" onChange={(event) => setEntries((rows) => rows.map((row, i) => i === index ? { ...row, amount: event.target.value } : row))} required step="0.0001" type="number" value={entry.amount} /></label>
                <button aria-label={`Remove entry ${index + 1}`} className="icon-button" disabled={entries.length <= 2} onClick={() => setEntries((rows) => rows.filter((_, i) => i !== index))} type="button">×</button>
              </div>)}
            </div>
            <button className="button button-primary" disabled={busy || roleLoading} type="submit">{busy ? "Saving…" : editingId ? "Save changes" : "Create template"}</button>
          </form>
        </section>
      )}
      {!canWrite && <p className="muted">Recurring templates are read-only for your company role.</p>}
      <section className="panel">
        <div className="section-heading"><div><p className="eyebrow">SCHEDULES</p><h2>Templates</h2></div><span className="count-pill">{templates.length} templates</span></div>
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Template</th><th>Voucher</th><th>Frequency</th><th>Next due</th><th>Last posted</th><th>Status</th>{canWrite && <th>Actions</th>}</tr></thead>
          <tbody>{templates.map((template) => <tr key={template.id}>
            <td><strong>{template.name}</strong>{template.end_date && <small className="muted"> · ends {template.end_date}</small>}</td>
            <td>{template.voucher_type}</td><td>{template.frequency}</td><td>{template.next_run_date}</td>
            <td>{template.last_run_date ?? "—"}{template.last_voucher_id && <Link className="table-link" href={`/vouchers/${template.last_voucher_id}`}> · Open voucher</Link>}</td>
            <td><span className={`status-badge ${template.status === "ACTIVE" ? "success-badge" : "muted-badge"}`}>{template.status}</span></td>
            {canWrite && <td className="table-actions">{template.status !== "COMPLETED" && <><button className="text-button" onClick={() => edit(template)} type="button">Edit</button>{template.status === "ACTIVE" ? <button className="text-button" onClick={() => void setStatus(template, "PAUSED")} type="button">Pause</button> : <button className="text-button" onClick={() => void setStatus(template, "ACTIVE")} type="button">Resume</button>}{template.status === "ACTIVE" && <button className="text-button" onClick={() => void runOne(template)} type="button">Run now</button>}</>}</td>}
          </tr>)}</tbody>
        </table></div>
      </section>
    </div>
  );
}
