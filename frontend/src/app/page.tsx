"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { useAuthCompany } from "@/context/AuthCompanyContext";

export default function Home() {
  const { token, activeCompany, ready } = useAuthCompany();
  const router = useRouter();

  useEffect(() => {
    if (!ready) return;
    router.replace(token ? (activeCompany ? "/dashboard" : "/companies") : "/login");
  }, [activeCompany, ready, router, token]);

  return <div className="loading-screen">Opening your workspace…</div>;
}
