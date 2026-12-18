"use client";

import { useCallback, useEffect, useState } from "react";

import { useCompanyRole } from "@/hooks/useCompanyRole";
import { listEmailOutbox } from "@/lib/api";
import type { EmailOutboxEntry } from "@/lib/types";

export default function OutboxPage() {
  const { role, loading: roleLoading } = useCompanyRole();
  const [messages, setMessages] = useState<EmailOutboxEntry[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      setMessages(await listEmailOutbox());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load email outbox.");
    }
  }, []);

  useEffect(() => {
    if (!roleLoading && (role === "OWNER" || role === "ACCOUNTANT")) {
      let active = true;
      void listEmailOutbox()
        .then((rows) => {
          if (active) setMessages(rows);
        })
        .catch((reason: unknown) => {
          if (active) setError(reason instanceof Error ? reason.message : "Could not load email outbox.");
        });
      return () => {
        active = false;
      };
    }
    return undefined;
  }, [role, roleLoading]);

  if (roleLoading) return <p className="muted">Checking company permissions…</p>;
  if (role !== "OWNER" && role !== "ACCOUNTANT") {
    return <div className="empty-state"><strong>Outbox access is restricted.</strong><p>Only company owners and accountants can inspect queued email jobs.</p></div>;
  }

  return (
    <div className="page-stack">
      <div className="page-heading"><div><p className="eyebrow">DELIVERY QUEUE</p><h1>Email outbox</h1><p className="muted">Invoice delivery status, retry count, and last provider error.</p></div><button className="button button-secondary" onClick={() => void load()} type="button">Refresh</button></div>
      {error && <p className="form-error" role="alert">{error}</p>}
      <section className="panel">
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Queued</th><th>Recipient</th><th>Subject</th><th>Status</th><th>Attempts</th><th>Last error</th><th>Sent</th></tr></thead>
          <tbody>{messages.map((message) => <tr key={message.id}>
            <td>{new Date(message.created_at).toLocaleString()}</td><td>{message.to_email}</td><td>{message.subject}</td>
            <td><span className={`status-badge ${message.status === "SENT" ? "success-badge" : message.status === "FAILED" ? "warning-badge" : ""}`}>{message.status}</span></td>
            <td>{message.attempts} / {message.max_attempts}</td><td className="outbox-error">{message.last_error ?? "—"}</td><td>{message.sent_at ? new Date(message.sent_at).toLocaleString() : "—"}</td>
          </tr>)}</tbody>
        </table></div>
        {!messages.length && !error && <p className="muted">No email messages are queued for this company.</p>}
      </section>
    </div>
  );
}
