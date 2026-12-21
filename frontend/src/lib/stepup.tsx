"use client";

import { ShieldCheck } from "lucide-react";
import * as React from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

// Sensitive actions (mode escalation, resume, broker credentials, user admin) need a fresh
// password + TOTP confirmation. The resulting step-up token is short-lived and kept in memory.

interface Pending {
  resolve: (token: string) => void;
  reject: (err: Error) => void;
  reason: string;
}

const StepUpContext = React.createContext<((reason: string) => Promise<string>) | null>(null);

export function StepUpProvider({ children }: { children: React.ReactNode }) {
  const { state } = useAuth();
  const cached = React.useRef<{ token: string; expires: number } | null>(null);
  const [pending, setPending] = React.useState<Pending | null>(null);
  const [password, setPassword] = React.useState("");
  const [code, setCode] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  const requestStepUp = React.useCallback((reason: string) => {
    const c = cached.current;
    if (c && c.expires - Date.now() > 20_000) return Promise.resolve(c.token);
    return new Promise<string>((resolve, reject) => {
      setPassword("");
      setCode("");
      setError(null);
      setPending({ resolve, reject, reason });
    });
  }, []);

  const mfa = state.status === "authenticated" && state.user.mfa_enabled;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!pending) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ step_up_token: string; expires_at: string }>("/auth/step-up", {
        body: { password, ...(code ? { totp_code: code } : {}) },
      });
      cached.current = { token: res.step_up_token, expires: new Date(res.expires_at).getTime() };
      pending.resolve(res.step_up_token);
      setPending(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
      setPassword("");
    }
  }

  return (
    <StepUpContext.Provider value={requestStepUp}>
      {children}
      <Dialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open && pending) {
            pending.reject(new Error("Confirmation cancelled"));
            setPending(null);
          }
        }}
      >
        <DialogContent title="Confirm it's you" description={pending?.reason}>
          <form onSubmit={submit} className="space-y-3">
            <Field label="Password">
              <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus />
            </Field>
            {mfa ? (
              <Field label="Authenticator code">
                <Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className="num tracking-[0.3em]" />
              </Field>
            ) : (
              <p className="rounded-sm border border-warn/40 bg-warn-dim px-2.5 py-2 text-[12px] text-warn">
                Multi-factor authentication is not enabled on your account. Sensitive actions require it: enable it under System Settings.
              </p>
            )}
            {error ? <p className="text-[12px] text-down">{error}</p> : null}
            <div className="flex justify-end gap-2 pt-1">
              <Button type="submit" variant="primary" disabled={busy || !password}>
                <ShieldCheck /> Confirm
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </StepUpContext.Provider>
  );
}

export function useStepUp() {
  const ctx = React.useContext(StepUpContext);
  if (!ctx) throw new Error("useStepUp outside StepUpProvider");
  return ctx;
}
