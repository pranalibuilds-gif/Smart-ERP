"use client";

import { useEffect } from "react";
import { useAuthStore } from "@/stores/auth-store";

export const AuthProvider = ({ children }: { children: React.ReactNode }) => {
  const { isAuthenticated, refreshSession } = useAuthStore();

  useEffect(() => {
    if (isAuthenticated) {
      refreshSession().catch(() => {
        console.log("Session recovery failed, user must log in again.");
      });
    }
  }, [isAuthenticated, refreshSession]);

  return <>{children}</>;
};
