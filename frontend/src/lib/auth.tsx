"use client";

import { useRouter } from "next/navigation";
import * as React from "react";

import { api, ApiError, refreshSession, setAccessToken } from "@/lib/api";
import type { User } from "@/lib/types";

type AuthState =
  | { status: "loading"; user: null }
  | { status: "anonymous"; user: null }
  | { status: "authenticated"; user: User };

interface AuthContextValue {
  state: AuthState;
  login: (email: string, password: string, totp?: string) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = React.useState<AuthState>({ status: "loading", user: null });

  const loadUser = React.useCallback(async () => {
    try {
      const user = await api<User>("/auth/me");
      setState({ status: "authenticated", user });
    } catch {
      setState({ status: "anonymous", user: null });
    }
  }, []);

  React.useEffect(() => {
    (async () => {
      if (await refreshSession()) await loadUser();
      else setState({ status: "anonymous", user: null });
    })();
  }, [loadUser]);

  // Keep the short-lived access token fresh while the tab is open.
  React.useEffect(() => {
    if (state.status !== "authenticated") return;
    const id = window.setInterval(() => void refreshSession(), 10 * 60 * 1000);
    return () => window.clearInterval(id);
  }, [state.status]);

  const login = React.useCallback(
    async (email: string, password: string, totp?: string) => {
      const body = await api<{ access_token: string }>("/auth/login", {
        body: { email, password, ...(totp ? { totp_code: totp } : {}) },
      });
      setAccessToken(body.access_token);
      await loadUser();
    },
    [loadUser],
  );

  const logout = React.useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
    }
    setAccessToken(null);
    setState({ status: "anonymous", user: null });
  }, []);

  const value = React.useMemo(() => ({ state, login, logout, reload: loadUser }), [state, login, logout, loadUser]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

export function useUser(): User {
  const { state } = useAuth();
  if (state.status !== "authenticated") throw new Error("not authenticated");
  return state.user;
}

const RANK = { viewer: 0, trader: 1, admin: 2 } as const;

export function hasRole(user: User, minimum: keyof typeof RANK) {
  return RANK[user.role] >= RANK[minimum];
}

export function useRequireAuth() {
  const { state } = useAuth();
  const router = useRouter();
  React.useEffect(() => {
    if (state.status === "anonymous") router.replace("/login");
  }, [state.status, router]);
  return state;
}
