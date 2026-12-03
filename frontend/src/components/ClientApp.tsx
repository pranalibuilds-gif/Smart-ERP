"use client";

import { useEffect, useState, type ReactNode } from "react";

import { AppShell } from "@/components/AppShell";
import { AuthCompanyProvider } from "@/context/AuthCompanyContext";

export function ClientApp({ children }: { children: ReactNode }) {
  const [mounted, setMounted] = useState(false);

  // The application is browser-driven; mounting after hydration avoids SSR mismatch.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => setMounted(true), []);
  /* eslint-enable react-hooks/set-state-in-effect */

  if (!mounted) return <div className="loading-screen">Loading SmartERP…</div>;
  return (
    <AuthCompanyProvider>
      <AppShell>{children}</AppShell>
    </AuthCompanyProvider>
  );
}
