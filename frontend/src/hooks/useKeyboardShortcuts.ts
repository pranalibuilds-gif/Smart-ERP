"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";

import { useAuthCompany } from "@/context/AuthCompanyContext";

export function useKeyboardShortcuts() {
  const { token, activeCompany } = useAuthCompany();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.defaultPrevented) return;
      if (event.ctrlKey && event.key.toLowerCase() === "s") {
        event.preventDefault();
        const form = Array.from(
          document.querySelectorAll<HTMLFormElement>("form[data-hotkey-form]"),
        ).find((candidate) => candidate.getClientRects().length > 0);
        if (form) {
          form.requestSubmit();
        }
        return;
      }
      if (event.key === "Escape") {
        const modal = Array.from(
          document.querySelectorAll<HTMLElement>('[data-modal="open"]'),
        ).find((candidate) => candidate.getClientRects().length > 0);
        if (modal) {
          const closeButton =
            modal.querySelector<HTMLButtonElement>("[data-close-modal]");
          if (closeButton) {
            event.preventDefault();
            closeButton.click();
            return;
          }
        }
        if (pathname !== "/dashboard" && token) {
          event.preventDefault();
          router.back();
        }
        return;
      }
      if (!token) return;

      const voucherRoutes: Record<string, string> = {
        F5: "/vouchers/new?type=PAYMENT",
        F6: "/vouchers/new?type=RECEIPT",
        F7: "/vouchers/new?type=JOURNAL",
        F8: "/vouchers/new?type=SALES",
        F9: "/vouchers/new?type=PURCHASE",
      };
      if (event.key === "F1") {
        event.preventDefault();
        router.push("/companies");
      } else if (voucherRoutes[event.key]) {
        event.preventDefault();
        if (activeCompany) router.push(voucherRoutes[event.key]);
      } else if (event.altKey && event.key.toLowerCase() === "b") {
        event.preventDefault();
        if (activeCompany) router.push("/reports/balance-sheet");
      } else if (event.altKey && event.key.toLowerCase() === "p") {
        event.preventDefault();
        if (activeCompany) router.push("/reports/profit-loss");
      } else if (event.altKey && event.key.toLowerCase() === "t") {
        event.preventDefault();
        if (activeCompany) router.push("/reports/trial-balance");
      } else if (event.altKey && event.key.toLowerCase() === "r") {
        event.preventDefault();
        if (activeCompany) router.push("/reports/stock-summary");
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeCompany, pathname, router, token]);
}
