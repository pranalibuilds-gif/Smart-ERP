"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { KeyboardForm } from "@/components/KeyboardForm";
import { api } from "@/lib/api";
import type { Company } from "@/lib/types";
import { useAuthCompany } from "@/context/AuthCompanyContext";

export default function CompaniesPage() {
  const { token, activeCompany, selectCompany } = useAuthCompany();
  const router = useRouter();
  const [companies, setCompanies] = useState<Company[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const thisYear = new Date().getFullYear();

  useEffect(() => {
    if (!token) return;
    void api<Company[]>("/companies", { skipCompany: true })
      .then((rows) => {
        setCompanies(rows);
        const selected = rows.find((company) => company.id === activeCompany?.id);
        if (selected) selectCompany(selected);
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load companies.");
      });
  }, [activeCompany?.id, selectCompany, token]);

  async function createCompany(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    const form = new FormData(event.currentTarget);
    try {
      const company = await api<Company>("/companies", {
        method: "POST",
        skipCompany: true,
        body: JSON.stringify({
          name: String(form.get("name")),
          address: String(form.get("address")) || null,
          state: String(form.get("state")) || null,
          state_code: String(form.get("state_code")) || null,
          tax_id: String(form.get("tax_id")) || null,
          phone: String(form.get("phone")) || null,
          email: String(form.get("email")) || null,
          fy_start: String(form.get("fy_start")),
          fy_end: String(form.get("fy_end")),
        }),
      });
      selectCompany(company);
      router.push("/dashboard");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create company.");
    } finally {
      setBusy(false);
    }
  }

  function openCompany(company: Company) {
    selectCompany(company);
    router.push("/dashboard");
  }

  return (
    <div className="content-grid company-grid">
      <section>
        <div className="page-heading">
          <div>
            <p className="eyebrow">COMPANY GATEWAY</p>
            <h1>Select a workspace</h1>
            <p className="muted">Choose a company or create a new set of books.</p>
          </div>
          <span className="count-pill">{companies.length} / 5 active</span>
        </div>
        <div className="company-list">
          {companies.map((company) => (
            <button
              className={
                company.id === activeCompany?.id
                  ? "company-card selected"
                  : "company-card"
              }
              key={company.id}
              onClick={() => openCompany(company)}
              type="button"
            >
              <span className="company-icon">{company.name.slice(0, 1)}</span>
              <span className="company-card-main">
                <strong>{company.name}</strong>
                <small>
                  FY {company.fy_start} — {company.fy_end}
                </small>
              </span>
              <span className="company-card-meta">
                {company.state ?? "Business workspace"}
              </span>
              <span aria-hidden="true" className="arrow">
                →
              </span>
            </button>
          ))}
          {!companies.length && (
            <div className="empty-state">
              <span className="empty-icon">01</span>
              <strong>Your company books start here</strong>
              <p>Create a company to seed its default chart of accounts.</p>
            </div>
          )}
        </div>
      </section>

      <section className="panel create-company-panel">
        <p className="eyebrow">NEW WORKSPACE</p>
        <h2>Create a company</h2>
        <p className="muted">Financial dates are checked on every voucher.</p>
        <KeyboardForm className="form-stack" onSubmit={createCompany}>
          <label className="field">
            <span>Company name</span>
            <input autoFocus name="name" required />
          </label>
          <div className="form-row">
            <label className="field">
              <span>Financial year starts</span>
              <input
                defaultValue={`${thisYear}-01-01`}
                name="fy_start"
                required
                type="date"
              />
            </label>
            <label className="field">
              <span>Financial year ends</span>
              <input
                defaultValue={`${thisYear}-12-31`}
                name="fy_end"
                required
                type="date"
              />
            </label>
          </div>
          <label className="field">
            <span>Address</span>
            <input name="address" />
          </label>
          <div className="form-row">
            <label className="field">
              <span>State</span>
              <input name="state" />
            </label>
            <label className="field">
              <span>GST state code</span>
              <input inputMode="numeric" maxLength={2} minLength={2} name="state_code" pattern="[0-9]{2}" placeholder="27" />
            </label>
            <label className="field">
              <span>Tax ID (optional)</span>
              <input name="tax_id" />
            </label>
          </div>
          <div className="form-row">
            <label className="field">
              <span>Phone</span>
              <input name="phone" />
            </label>
            <label className="field">
              <span>Business email</span>
              <input name="email" type="email" />
            </label>
          </div>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button
            className="button button-primary button-wide"
            disabled={busy || companies.length >= 5}
          >
            {busy ? "Creating workspace…" : "Create company"}
          </button>
          {companies.length >= 5 && (
            <p className="form-hint">The five-company limit has been reached.</p>
          )}
        </KeyboardForm>
      </section>
    </div>
  );
}
