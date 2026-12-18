"use client";

import { useEffect, useState } from "react";

import { useAuthCompany } from "@/context/AuthCompanyContext";
import { listMembers } from "@/lib/api";
import type { CompanyRole } from "@/lib/types";

export function useCompanyRole(): {
  role: CompanyRole | null;
  loading: boolean;
} {
  const { activeCompany, user } = useAuthCompany();
  const [membershipRole, setMembershipRole] = useState<{
    companyId: string;
    role: CompanyRole | null;
  } | null>(null);

  useEffect(() => {
    let active = true;
    if (!activeCompany || !user || activeCompany.owner_id === user.id) {
      return () => {
        active = false;
      };
    }
    void listMembers()
      .then((members) => {
        if (!active) return;
        const membership = members.find(
          (member) => member.user_id === user.id && member.status === "ACTIVE",
        );
        setMembershipRole({
          companyId: activeCompany.id,
          role: membership?.role ?? null,
        });
      })
      .catch(() => {
        if (active) {
          setMembershipRole({ companyId: activeCompany.id, role: null });
        }
      });
    return () => {
      active = false;
    };
  }, [activeCompany, user]);

  if (activeCompany?.owner_id === user?.id && activeCompany) {
    return { role: "OWNER", loading: false };
  }
  const currentMembership =
    membershipRole && membershipRole.companyId === activeCompany?.id
      ? membershipRole.role
      : null;
  return {
    role: currentMembership,
    loading: Boolean(activeCompany && user && membershipRole?.companyId !== activeCompany.id),
  };
}
