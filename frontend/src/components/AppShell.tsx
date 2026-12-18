"use client";

import Link from "next/link";
import { Suspense, useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";

import { useAuthCompany } from "@/context/AuthCompanyContext";
import { CommandPalette } from "@/components/CommandPalette";
import { useCompanyRole } from "@/hooks/useCompanyRole";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";

const navItems = [
  { href: "/dashboard", label: "Overview" },
  { href: "/masters", label: "Masters" },
  { href: "/vouchers", label: "Vouchers" },
  { href: "/reports/trial-balance", label: "Reports" },
  { href: "/reports/gst-register", label: "GST Register" },
  { href: "/reports/gst-summary", label: "GST Summary" },
  { href: "/banking", label: "Banking & Cheques" },
  { href: "/sales-documents", label: "Quotations / Proforma" },
  { href: "/inventory/warehouses", label: "Warehouses" },
  { href: "/vouchers/recurring", label: "Recurring vouchers" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { ready } = useAuthCompany();

  if (!ready) return <div className="loading-screen">Loading SmartERP…</div>;
  return (
    <Suspense fallback={<div className="loading-screen">Loading SmartERP…</div>}>
      <AppShellContent>{children}</AppShellContent>
    </Suspense>
  );
}

function AppShellContent({ children }: { children: ReactNode }) {
  const { token, user, activeCompany, signOut } = useAuthCompany();
  const pathname = usePathname();
  const router = useRouter();
  const { role } = useCompanyRole();
  useKeyboardShortcuts();

  const authPage = pathname === "/login" || pathname === "/register";
  const companyPage = pathname === "/companies";

  useEffect(() => {
    if (!token && !authPage && pathname !== "/") router.replace("/login");
    else if (token && authPage) {
      router.replace(activeCompany ? "/dashboard" : "/companies");
    } else if (token && !companyPage && !activeCompany) {
      router.replace("/companies");
    }
  }, [
    activeCompany,
    authPage,
    companyPage,
    pathname,
    router,
    token,
  ]);

  useEffect(() => {
    function handleUnauthorized() {
      signOut();
      router.replace("/login");
    }
    window.addEventListener("smarterp:unauthorized", handleUnauthorized);
    return () =>
      window.removeEventListener("smarterp:unauthorized", handleUnauthorized);
  }, [router, signOut]);

  if (!token && !authPage && pathname !== "/") {
    return <div className="loading-screen">Loading SmartERP…</div>;
  }

  return (
    <div className="app-frame">
      {token && !authPage && (
        <aside className="sidebar">
          <Link className="brand" href={activeCompany ? "/dashboard" : "/companies"}>
            <span className="brand-mark">S</span>
            <span>
              <strong>SmartERP</strong>
              <small>Finance workspace</small>
            </span>
          </Link>
          <div className="workspace-chip">
            <span className="eyebrow">ACTIVE COMPANY</span>
            <strong>{activeCompany?.name ?? "Choose a company"}</strong>
            <button
              className="text-button"
              onClick={() => router.push("/companies")}
              type="button"
            >
              Switch workspace <kbd>F1</kbd>
            </button>
          </div>
          <nav className="main-nav" aria-label="Main navigation">
            {navItems
              .filter(
                (item) =>
                  !["/settings/team", "/exports/outbox"].includes(item.href) ||
                  role === "OWNER" ||
                  role === "ACCOUNTANT",
              )
              .concat(
                role === "OWNER" || role === "ACCOUNTANT"
                  ? [
                      { href: "/settings/team", label: "Team & Audit" },
                      { href: "/exports/outbox", label: "Email Outbox" },
                    ]
                  : [],
              )
              .map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className={
                  pathname.startsWith(item.href) ? "nav-link active" : "nav-link"
                }
              >
                {item.label}
              </Link>
              ))}
          </nav>
          <div className="sidebar-bottom">
            <div className="user-card">
              <span className="avatar">
                {(user?.full_name ?? "U").slice(0, 1).toUpperCase()}
              </span>
              <span>
                <strong>{user?.full_name ?? "SmartERP user"}</strong>
                <small>{user?.role ?? "member"}</small>
              </span>
            </div>
            <button
              className="signout-button"
              onClick={() => {
                signOut();
                router.replace("/login");
              }}
              type="button"
            >
              Sign out
            </button>
          </div>
        </aside>
      )}
      <div className="main-column">
        {token && !authPage && (
          <header className="topbar">
            <div className="breadcrumb">
              <span>Workspace</span>
              <span className="breadcrumb-divider">/</span>
              <strong>{pathname.split("/").filter(Boolean).at(-1) ?? "home"}</strong>
            </div>
            <div className="topbar-actions">
              <button
                className="global-search-trigger"
                onClick={() => document.dispatchEvent(new Event("smarterp:open-search"))}
                type="button"
              >
                <span>⌕ Search</span><kbd>Ctrl K</kbd>
              </button>
              <span className="online-indicator">API workspace</span>
              <span className="shortcut-hint">
                <kbd>Ctrl</kbd> + <kbd>S</kbd> save
              </span>
            </div>
          </header>
        )}
        <main className={token && !authPage ? "page-content" : "auth-content"}>
          {children}
        </main>
      </div>
      {token && !authPage && <CommandPalette />}
    </div>
  );
}
