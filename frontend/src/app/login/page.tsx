"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { KeyboardForm } from "@/components/KeyboardForm";
import { useAuthCompany } from "@/context/AuthCompanyContext";

export default function LoginPage() {
  const { signIn } = useAuthCompany();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    const form = new FormData(event.currentTarget);
    try {
      await signIn(String(form.get("email")), String(form.get("password")));
      router.replace("/companies");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign-in failed.");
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
      <p className="eyebrow">WELCOME BACK</p>
      <h1>Sign in to your books.</h1>
      <p className="muted">
        Continue with your company workspace and keep every entry in balance.
      </p>
      <KeyboardForm className="form-stack" onSubmit={submit}>
        <label className="field">
          <span>Email address</span>
          <input
            autoComplete="email"
            autoFocus
            name="email"
            placeholder="you@company.com"
            required
            type="email"
          />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            autoComplete="current-password"
            name="password"
            placeholder="Your password"
            required
            type="password"
          />
        </label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button className="button button-primary button-wide" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </KeyboardForm>
      <p className="auth-footer">
        New to SmartERP? <Link href="/register">Create an account</Link>
      </p>
      <p className="form-hint">
        <kbd>Enter</kbd> moves through fields <span>·</span> <kbd>Ctrl</kbd>+
        <kbd>S</kbd> submits
      </p>
    </section>
  );
}
