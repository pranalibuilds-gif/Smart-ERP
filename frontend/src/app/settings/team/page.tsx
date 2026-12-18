"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAuthCompany } from "@/context/AuthCompanyContext";
import { useCompanyRole } from "@/hooks/useCompanyRole";
import {
  inviteMember,
  listAuditLogs,
  listMembers,
  revokeMember,
  updateMemberRole,
} from "@/lib/api";
import type { AuditLogEntry, CompanyMember, CompanyRole } from "@/lib/types";

const roles: CompanyRole[] = [
  "OWNER",
  "ACCOUNTANT",
  "BILLING_OPERATOR",
  "VIEWER",
];

export default function TeamPage() {
  const { user } = useAuthCompany();
  const { role, loading: roleLoading } = useCompanyRole();
  const [members, setMembers] = useState<CompanyMember[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [email, setEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<CompanyRole>("BILLING_OPERATOR");
  const [actionFilter, setActionFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const canManage = role === "OWNER";

  const load = useCallback(async () => {
    setError("");
    try {
      const [memberRows, auditRows] = await Promise.all([
        listMembers(),
        listAuditLogs({
          action: actionFilter || undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
        }),
      ]);
      setMembers(memberRows);
      setAuditLogs(auditRows);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load team details.");
    }
  }, [actionFilter, dateFrom, dateTo]);

  useEffect(() => {
    if (!roleLoading && (role === "OWNER" || role === "ACCOUNTANT")) {
      let active = true;
      void Promise.all([
        listMembers(),
        listAuditLogs({
          action: actionFilter || undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
        }),
      ])
        .then(([memberRows, auditRows]) => {
          if (!active) return;
          setMembers(memberRows);
          setAuditLogs(auditRows);
          setError("");
        })
        .catch((reason: unknown) => {
          if (active) setError(reason instanceof Error ? reason.message : "Could not load team details.");
        });
      return () => {
        active = false;
      };
    }
    return undefined;
  }, [actionFilter, dateFrom, dateTo, role, roleLoading]);

  async function submitInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await inviteMember({ email, role: inviteRole });
      setEmail("");
      setNotice("Invitation created.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not invite member.");
    } finally {
      setBusy(false);
    }
  }

  async function changeRole(member: CompanyMember, nextRole: CompanyRole) {
    setError("");
    try {
      await updateMemberRole(member.id, nextRole);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update role.");
    }
  }

  async function revoke(member: CompanyMember) {
    if (!window.confirm(`Revoke access for ${member.invited_email}?`)) return;
    setError("");
    try {
      await revokeMember(member.id);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not revoke access.");
    }
  }

  if (roleLoading) return <p className="muted">Checking company permissions…</p>;
  if (role !== "OWNER" && role !== "ACCOUNTANT") {
    return (
      <div className="page-stack">
        <PageHeading />
        <div className="empty-state"><strong>Team and audit access is restricted.</strong><p>Ask a company owner or accountant to review memberships and audit activity.</p></div>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <PageHeading />
      {error && <p className="form-error" role="alert">{error}</p>}
      {notice && <p className="success-message" role="status">{notice}</p>}
      {canManage && (
        <section className="panel">
          <div className="section-heading"><div><p className="eyebrow">INVITE A TEAMMATE</p><h2>Company access</h2></div></div>
          <form className="form-row team-invite-form" data-hotkey-form onSubmit={(event) => void submitInvite(event)}>
            <label className="field"><span>Email address</span><input autoComplete="email" onChange={(event) => setEmail(event.target.value)} required type="email" value={email} /></label>
            <label className="field"><span>Role</span><select onChange={(event) => setInviteRole(event.target.value as CompanyRole)} value={inviteRole}>{roles.map((item) => <option key={item}>{item}</option>)}</select></label>
            <button className="button button-primary" disabled={busy} type="submit">{busy ? "Inviting…" : "Invite member"}</button>
          </form>
        </section>
      )}
      <section className="panel">
        <div className="section-heading"><div><p className="eyebrow">MEMBERS</p><h2>Company team</h2></div><span className="count-pill">{members.length} members</span></div>
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Email</th><th>Role</th><th>Status</th><th>Added</th>{canManage && <th>Actions</th>}</tr></thead>
          <tbody>{members.map((member) => <tr key={member.id}>
            <td><strong>{member.invited_email}</strong>{member.user_id === user?.id && <small className="muted"> · you</small>}</td>
            <td>{canManage && member.status === "ACTIVE" && member.user_id !== user?.id
              ? <select aria-label={`Role for ${member.invited_email}`} onChange={(event) => void changeRole(member, event.target.value as CompanyRole)} value={member.role}>{roles.map((item) => <option key={item}>{item}</option>)}</select>
              : member.role}</td>
            <td><span className={`status-badge ${member.status === "ACTIVE" ? "success-badge" : "warning-badge"}`}>{member.status}</span></td>
            <td>{new Date(member.created_at).toLocaleDateString()}</td>
            {canManage && <td>{member.status !== "REVOKED" && member.user_id !== user?.id && <button className="text-button text-button-danger" onClick={() => void revoke(member)} type="button">Revoke</button>}</td>}
          </tr>)}</tbody>
        </table></div>
        {role === "ACCOUNTANT" && <p className="muted">Only owners can invite, change roles, or revoke access.</p>}
      </section>
      <section className="panel">
        <div className="section-heading"><div><p className="eyebrow">AUDIT TRAIL</p><h2>Company activity</h2></div></div>
        <div className="form-row audit-filters">
          <label className="field"><span>Action</span><input onChange={(event) => setActionFilter(event.target.value)} placeholder="Filter by action" value={actionFilter} /></label>
          <label className="field"><span>From</span><input onChange={(event) => setDateFrom(event.target.value)} type="date" value={dateFrom} /></label>
          <label className="field"><span>To</span><input onChange={(event) => setDateTo(event.target.value)} type="date" value={dateTo} /></label>
          <button className="button button-secondary" onClick={() => void load()} type="button">Apply filters</button>
        </div>
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Time</th><th>Action</th><th>Entity</th><th>Details</th></tr></thead>
          <tbody>{auditLogs.map((entry) => <tr key={entry.id}><td>{new Date(entry.created_at).toLocaleString()}</td><td><span className="tag">{entry.action}</span></td><td>{entry.entity_type} · <span className="mono">{entry.entity_id.slice(0, 8)}</span></td><td>{entry.details ? JSON.stringify(entry.details) : "—"}</td></tr>)}</tbody>
        </table></div>
        {auditLogs.length === 0 && <p className="muted">No audit entries match these filters.</p>}
      </section>
    </div>
  );
}

function PageHeading() {
  return <div className="page-heading"><div><p className="eyebrow">COMPANY GOVERNANCE</p><h1>Team & audit log</h1><p className="muted">Manage company memberships and review recorded activity.</p></div></div>;
}
