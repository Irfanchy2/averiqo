"use client";

import { useRouter } from "next/navigation";
import * as React from "react";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function LoginPage() {
  const { state, login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [code, setCode] = React.useState("");
  const [needCode, setNeedCode] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    if (state.status === "authenticated") router.replace("/");
  }, [state.status, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password, needCode ? code : undefined);
    } catch (err) {
      if (err instanceof ApiError && err.code === "mfa_required") {
        setNeedCode(true);
      } else {
        setError(errorMessage(err));
        setCode("");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-[360px]">
        <div className="mb-6 flex items-baseline gap-2">
          <span className="text-[15px] font-semibold tracking-[0.22em] text-fg">AVERIQO</span>
          <span className="text-[11px] text-dim">trading platform</span>
        </div>
        <form onSubmit={submit} className="space-y-3 rounded-md border border-line bg-panel p-5">
          <Field label="Email">
            <Input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
          </Field>
          <Field label="Password">
            <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </Field>
          {needCode ? (
            <Field label="Authenticator code" hint="Six digits from your authenticator app">
              <Input
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                className="num tracking-[0.3em]"
                autoFocus
              />
            </Field>
          ) : null}
          {error ? <p className="text-[12px] text-down">{error}</p> : null}
          <Button type="submit" variant="primary" size="lg" className="w-full" disabled={busy}>
            {busy ? "Signing in…" : needCode ? "Verify" : "Sign in"}
          </Button>
        </form>
        <p className="mt-4 text-[11px] leading-relaxed text-dim">
          Accounts are created by an administrator. Trading involves substantial risk of loss; nothing in this platform is a
          guarantee of profit.
        </p>
      </div>
    </main>
  );
}
