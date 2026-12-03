"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { KeyboardForm } from "@/components/KeyboardForm";
import { useAuthCompany } from "@/context/AuthCompanyContext";

export default function RegisterPage() {
  const { signUp } = useAuthCompany();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password"));
    if (password !== String(form.get("confirm_password"))) {
      setError("Passwords do not match.");
      setBusy(false);
      return;
    }
    try {
      await signUp(
        String(form.get("email")),
        password,
        String(form.get("full_name")),
      );
      router.replace("/companies");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Registration failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="auth-card">
      <div className="auth-brand">
        <span className="brand-mark">S</span>
        <span className="eyebrow">SMARTERP WORKSPACE</span>
      </div>
      <p className="eyebrow">GET STARTED</p>
      <h1>Set up your account.</h1>
      <p className="muted">
        Create a secure workspace for your books, stock, and reporting.
      </p>
      <KeyboardForm className="form-stack" onSubmit={submit}>
        <label className="field">
          <span>Full name</span>
          <input autoComplete="name" name="full_name" required />
        </label>
        <label className="field">
          <span>Email address</span>
          <input autoComplete="email" name="email" required type="email" />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            autoComplete="new-password"
            minLength={8}
            name="password"
            required
            type="password"
          />
        </label>
        <label className="field">
          <span>Confirm password</span>
          <input
            autoComplete="new-password"
            minLength={8}
            name="confirm_password"
            required
            type="password"
          />
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button className="button button-primary button-wide" disabled={busy}>
          {busy ? "Creating account…" : "Create account"}
        </button>
      </KeyboardForm>
      <p className="auth-footer">
        Already registered? <Link href="/login">Sign in</Link>
      </p>
    </section>
  );
}
