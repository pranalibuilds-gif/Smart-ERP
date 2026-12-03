"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { api, COMPANY_STORAGE_KEY, TOKEN_STORAGE_KEY } from "@/lib/api";
import type { AuthResponse, Company, User } from "@/lib/types";

interface AuthCompanyContextValue {
  token: string | null;
  user: User | null;
  activeCompany: Company | null;
  ready: boolean;
  signIn(email: string, password: string): Promise<void>;
  signUp(email: string, password: string, fullName: string): Promise<void>;
  selectCompany(company: Company): void;
  signOut(): void;
}

const AuthCompanyContext = createContext<AuthCompanyContextValue | null>(null);
const COMPANY_DETAILS_KEY = "smarterp.active_company_details";

export function AuthCompanyProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [activeCompany, setActiveCompany] = useState<Company | null>(null);
  const [ready, setReady] = useState(false);

  const signOut = useCallback(() => {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    window.localStorage.removeItem(COMPANY_STORAGE_KEY);
    window.localStorage.removeItem(COMPANY_DETAILS_KEY);
    setToken(null);
    setUser(null);
    setActiveCompany(null);
  }, []);

  // Restore client-only state after the first render so hydration markup stays stable.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    const storedToken = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    const storedCompanyId = window.localStorage.getItem(COMPANY_STORAGE_KEY);
    const storedCompany = window.localStorage.getItem(COMPANY_DETAILS_KEY);
    setToken(storedToken);
    if (storedCompany) {
      try {
        const company = JSON.parse(storedCompany) as Company;
        if (company.id === storedCompanyId) setActiveCompany(company);
        else {
          window.localStorage.removeItem(COMPANY_STORAGE_KEY);
          window.localStorage.removeItem(COMPANY_DETAILS_KEY);
        }
      } catch {
        window.localStorage.removeItem(COMPANY_STORAGE_KEY);
        window.localStorage.removeItem(COMPANY_DETAILS_KEY);
      }
    }
    setReady(true);
    if (storedToken) {
      void api<User>("/auth/me", { skipCompany: true })
        .then(setUser)
        .catch(() => signOut());
    }
  }, [signOut]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const saveAuth = useCallback((response: AuthResponse) => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, response.access_token);
    window.localStorage.removeItem(COMPANY_STORAGE_KEY);
    window.localStorage.removeItem(COMPANY_DETAILS_KEY);
    setToken(response.access_token);
    setUser(response.user);
    setActiveCompany(null);
  }, []);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const response = await api<AuthResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
        skipCompany: true,
      });
      saveAuth(response);
    },
    [saveAuth],
  );

  const signUp = useCallback(
    async (email: string, password: string, fullName: string) => {
      const response = await api<AuthResponse>("/auth/register", {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          full_name: fullName,
        }),
        skipCompany: true,
      });
      saveAuth(response);
    },
    [saveAuth],
  );

  const selectCompany = useCallback((company: Company) => {
    window.localStorage.setItem(COMPANY_STORAGE_KEY, company.id);
    window.localStorage.setItem(COMPANY_DETAILS_KEY, JSON.stringify(company));
    setActiveCompany(company);
  }, []);

  const value = useMemo(
    () => ({
      token,
      user,
      activeCompany,
      ready,
      signIn,
      signUp,
      selectCompany,
      signOut,
    }),
    [
      token,
      user,
      activeCompany,
      ready,
      signIn,
      signUp,
      selectCompany,
      signOut,
    ],
  );
  return (
    <AuthCompanyContext.Provider value={value}>
      {children}
    </AuthCompanyContext.Provider>
  );
}

export function useAuthCompany(): AuthCompanyContextValue {
  const value = useContext(AuthCompanyContext);
  if (!value) {
    throw new Error("useAuthCompany must be used within AuthCompanyProvider");
  }
  return value;
}
