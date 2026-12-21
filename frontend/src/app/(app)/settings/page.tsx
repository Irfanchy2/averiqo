"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Play, UserPlus } from "lucide-react";
import * as React from "react";

import { ErrorNote, PageBody, PageHeader } from "@/components/shell/page";
import { Badge, Dot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/card";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/input";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { hasRole, useAuth, useUser } from "@/lib/auth";
import { fmtDateTime, MODE_LABEL, tzOffsetLabel } from "@/lib/format";
import { useSystemStatus } from "@/lib/queries";
import { useStepUp } from "@/lib/stepup";
import type { OperatingMode, SystemStatus, User } from "@/lib/types";

const MODE_ORDER: OperatingMode[] = ["analysis", "paper", "demo_autonomous", "live_autonomous"];
const LIVE_PHRASE = "ENABLE LIVE TRADING";
const COMMON_TZ = ["Asia/Dubai", "UTC", "Europe/London", "America/New_York", "Asia/Tokyo", "Asia/Singapore", "Australia/Sydney", "Europe/Berlin"];

export default function SettingsPage() {
  const user = useUser();
  return (
    <>
      <PageHeader title="System Settings" description="Operating mode, security and preferences. Every change here is written to the audit log." />
      <PageBody>
        <OperatingModePanel />
        <div className="grid gap-3 xl:grid-cols-2">
          <PreferencesPanel />
          <SecurityPanel />
        </div>
        {hasRole(user, "admin") ? <UsersPanel /> : null}
      </PageBody>
    </>
  );
}

function OperatingModePanel() {
  const user = useUser();
  const status = useSystemStatus();
  const stepUp = useStepUp();
  const qc = useQueryClient();
  const [target, setTarget] = React.useState<OperatingMode | null>(null);
  const [reason, setReason] = React.useState("");
  const [confirmation, setConfirmation] = React.useState("");
  const s = status.data;
  const currentLevel = s ? MODE_ORDER.indexOf(s.operating_mode) : 0;

  const change = useMutation({
    mutationFn: async () => {
      if (!target || !s) throw new Error("No target mode");
      const escalate = MODE_ORDER.indexOf(target) > currentLevel;
      const body = { mode: target, reason, ...(target === "live_autonomous" ? { confirmation } : {}) };
      if (!escalate) return api<SystemStatus>("/system/mode/de-escalate", { body });
      const token = await stepUp(`Escalating to ${MODE_LABEL[target]} requires confirmation.`);
      return api<SystemStatus>("/system/mode/escalate", { body, stepUpToken: token });
    },
    onSuccess: (next) => {
      qc.setQueryData(["system-status"], next);
      setTarget(null);
      setReason("");
      setConfirmation("");
    },
  });
  const resume = useMutation({
    mutationFn: async () => {
      const token = await stepUp("Resuming trading after a halt requires confirmation.");
      return api<SystemStatus>("/system/resume", { body: { reason: reason || "Resume after review" }, stepUpToken: token });
    },
    onSuccess: (next) => qc.setQueryData(["system-status"], next),
  });

  return (
    <Panel>
      <PanelHeader
        title="Operating mode"
        meta={s ? `Current: ${MODE_LABEL[s.operating_mode]}${s.mode_changed_at ? ` since ${fmtDateTime(s.mode_changed_at)} UTC` : ""}` : undefined}
      />
      <PanelBody className="space-y-3">
        {s?.trading_halted ? (
          <div className="flex flex-wrap items-center gap-3 rounded-sm border border-down/50 bg-down-dim px-3 py-2">
            <div className="text-[12px] text-down">
              <b>Trading halted</b> {s.halted_at ? `at ${fmtDateTime(s.halted_at)} UTC` : ""} — {s.halt_reason}
            </div>
            {hasRole(user, "admin") ? (
              <Button size="sm" className="ml-auto" onClick={() => resume.mutate()} disabled={resume.isPending}>
                <Play /> Resume (admin + MFA)
              </Button>
            ) : (
              <span className="ml-auto text-[11px] text-dim">An administrator must resume.</span>
            )}
          </div>
        ) : null}
        {resume.error ? <ErrorNote error={new Error(errorMessage(resume.error))} /> : null}

        <div className="grid gap-2 md:grid-cols-4">
          {MODE_ORDER.map((mode, level) => {
            const gate = s?.mode_gates.find((g) => g.mode === mode);
            const current = s?.operating_mode === mode;
            const escalate = level > currentLevel;
            const canClick = !current && (escalate ? hasRole(user, "admin") && gate?.allowed : hasRole(user, "trader"));
            return (
              <div key={mode} className={`rounded-sm border px-3 py-2.5 ${current ? "border-accent/60 bg-accent-dim" : "border-line bg-panel-2"}`}>
                <div className="flex items-center gap-2">
                  <span className="num text-[10px] text-dim">L{level}</span>
                  <span className="text-[12.5px] font-medium">{MODE_LABEL[mode]}</span>
                  {current ? <Badge tone="accent">current</Badge> : null}
                </div>
                <p className="mt-1 min-h-[32px] text-[11px] leading-snug text-dim">{MODE_HELP[mode]}</p>
                {gate && !gate.allowed && !current ? (
                  <ul className="mt-1.5 space-y-0.5 text-[10.5px] text-warn">
                    {gate.reasons.map((r) => (
                      <li key={r} className="flex gap-1.5">
                        <Dot tone="warn" />
                        <span>{r}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {!current ? (
                  <Button size="sm" className="mt-2 w-full" disabled={!canClick} onClick={() => setTarget(mode)}>
                    {escalate ? <ArrowUp /> : <ArrowDown />} {escalate ? "Escalate" : "De-escalate"}
                  </Button>
                ) : null}
              </div>
            );
          })}
        </div>
        <p className="text-[11px] leading-relaxed text-dim">
          Escalation needs an administrator, MFA step-up and every gate satisfied; gates open only when the engines they depend on are
          implemented and healthy. Live autonomous also requires <code className="text-muted">ALLOW_LIVE_TRADING=true</code> on the server and
          the typed phrase. De-escalation is always allowed for traders.
        </p>
      </PanelBody>

      <Dialog open={target !== null} onOpenChange={(o) => !o && setTarget(null)}>
        <DialogContent title={target ? `Switch to ${MODE_LABEL[target]}` : ""} description="The reason is recorded in the audit log.">
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              change.mutate();
            }}
          >
            <Field label="Reason">
              <Input value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} required autoFocus />
            </Field>
            {target === "live_autonomous" ? (
              <Field label={`Type “${LIVE_PHRASE}” to confirm`}>
                <Input value={confirmation} onChange={(e) => setConfirmation(e.target.value)} />
              </Field>
            ) : null}
            {change.error ? <p className="text-[12px] text-down">{errorMessage(change.error)}</p> : null}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setTarget(null)}>
                Cancel
              </Button>
              <Button
                type="submit"
                variant={target === "live_autonomous" ? "danger" : "primary"}
                disabled={change.isPending || (target === "live_autonomous" && confirmation !== LIVE_PHRASE)}
              >
                Confirm
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </Panel>
  );
}

const MODE_HELP: Record<OperatingMode, string> = {
  analysis: "Analysis and recommendations only. No orders.",
  paper: "Simulated execution against live prices, clearly labelled as paper.",
  demo_autonomous: "Autonomous execution on a broker demo account only.",
  live_autonomous: "Autonomous execution with real money. Disabled by default.",
};

function PreferencesPanel() {
  const user = useUser();
  const { reload } = useAuth();
  const [tz, setTz] = React.useState(user.display_timezone);
  const [name, setName] = React.useState(user.full_name);
  const save = useMutation({
    mutationFn: () => api<User>("/auth/me", { method: "PATCH", body: { display_timezone: tz, full_name: name } }),
    onSuccess: () => reload(),
  });
  const options = COMMON_TZ.includes(user.display_timezone) ? COMMON_TZ : [user.display_timezone, ...COMMON_TZ];
  return (
    <Panel>
      <PanelHeader title="Preferences" />
      <PanelBody>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Field label="Display name">
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Display time zone" hint="Data is stored and processed in UTC; this only changes how times are shown.">
            <Select value={tz} onChange={(e) => setTz(e.target.value)}>
              {options.map((z) => (
                <option key={z} value={z}>
                  {z} ({tzOffsetLabel(z)})
                </option>
              ))}
            </Select>
          </Field>
          {save.error ? <p className="text-[12px] text-down">{errorMessage(save.error)}</p> : null}
          {save.isSuccess ? <p className="text-[12px] text-up">Saved.</p> : null}
          <Button type="submit" variant="primary" disabled={save.isPending}>
            Save preferences
          </Button>
        </form>
      </PanelBody>
    </Panel>
  );
}

function SecurityPanel() {
  const user = useUser();
  const { reload } = useAuth();
  const stepUp = useStepUp();
  const [enroll, setEnroll] = React.useState<{ secret: string; provisioning_uri: string } | null>(null);
  const [code, setCode] = React.useState("");
  const [pw, setPw] = React.useState({ current_password: "", new_password: "" });

  const start = useMutation({
    mutationFn: () => api<{ secret: string; provisioning_uri: string }>("/auth/mfa/enroll/start", { method: "POST" }),
    onSuccess: setEnroll,
  });
  const confirm = useMutation({
    mutationFn: () => api("/auth/mfa/enroll/confirm", { body: { totp_code: code } }),
    onSuccess: async () => {
      setEnroll(null);
      setCode("");
      await reload();
    },
  });
  const disable = useMutation({
    mutationFn: async () => {
      const token = await stepUp("Disabling MFA weakens account security.");
      return api("/auth/mfa/disable", { method: "POST", stepUpToken: token });
    },
    onSuccess: () => reload(),
  });
  const changePw = useMutation({
    mutationFn: () => api("/auth/password", { body: pw }),
    onSuccess: () => setPw({ current_password: "", new_password: "" }),
  });

  return (
    <Panel>
      <PanelHeader title="Security" />
      <PanelBody className="space-y-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-[12.5px] font-medium">Authenticator (TOTP)</span>
            <Badge tone={user.mfa_enabled ? "up" : "warn"}>{user.mfa_enabled ? "enabled" : "not enabled"}</Badge>
          </div>
          {user.mfa_enabled ? (
            <Button size="sm" variant="ghost" className="mt-2" onClick={() => disable.mutate()} disabled={disable.isPending}>
              Disable MFA
            </Button>
          ) : enroll ? (
            <form
              className="mt-2 space-y-2"
              onSubmit={(e) => {
                e.preventDefault();
                confirm.mutate();
              }}
            >
              <p className="text-[11.5px] text-muted">
                Add this key to your authenticator app (Google Authenticator, 1Password, Authy…), then enter the 6-digit code.
              </p>
              <code className="block rounded-sm border border-line bg-panel-2 px-2 py-1.5 font-mono text-[12px] tracking-wider break-all">{enroll.secret}</code>
              <a href={enroll.provisioning_uri} className="text-[11px] text-accent hover:underline">
                Open in authenticator app (otpauth link)
              </a>
              <div className="flex gap-2">
                <Input
                  inputMode="numeric"
                  maxLength={6}
                  value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                  className="num max-w-[140px] tracking-[0.3em]"
                  placeholder="000000"
                />
                <Button type="submit" variant="primary" disabled={code.length !== 6 || confirm.isPending}>
                  Verify &amp; enable
                </Button>
              </div>
              {confirm.error ? <p className="text-[12px] text-down">{errorMessage(confirm.error)}</p> : null}
            </form>
          ) : (
            <Button size="sm" variant="primary" className="mt-2" onClick={() => start.mutate()} disabled={start.isPending}>
              Set up MFA
            </Button>
          )}
          {disable.error ? <p className="mt-1 text-[12px] text-down">{errorMessage(disable.error)}</p> : null}
        </div>
        <form
          className="space-y-2 border-t border-line pt-3"
          onSubmit={(e) => {
            e.preventDefault();
            changePw.mutate();
          }}
        >
          <div className="text-[12.5px] font-medium">Change password</div>
          <div className="grid grid-cols-2 gap-2">
            <Input type="password" autoComplete="current-password" placeholder="Current" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
            <Input type="password" autoComplete="new-password" placeholder="New (12+ chars)" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
          </div>
          {changePw.error ? <p className="text-[12px] text-down">{errorMessage(changePw.error)}</p> : null}
          {changePw.isSuccess ? <p className="text-[12px] text-up">Password changed. Other sessions were signed out.</p> : null}
          <Button type="submit" size="sm" disabled={!pw.current_password || pw.new_password.length < 12 || changePw.isPending}>
            Update password
          </Button>
        </form>
      </PanelBody>
    </Panel>
  );
}

function UsersPanel() {
  const me = useUser();
  const stepUp = useStepUp();
  const qc = useQueryClient();
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<User[]>("/users") });
  const [open, setOpen] = React.useState(false);
  const [form, setForm] = React.useState({ email: "", full_name: "", password: "", role: "viewer" });
  const create = useMutation({
    mutationFn: async () => {
      const token = await stepUp("Creating a user grants access to the platform.");
      return api<User>("/users", { body: form, stepUpToken: token });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["users"] });
      setOpen(false);
      setForm({ email: "", full_name: "", password: "", role: "viewer" });
    },
  });
  const update = useMutation({
    mutationFn: async ({ id, patch }: { id: string; patch: Partial<Pick<User, "role" | "is_active">> }) => {
      const token = await stepUp("Changing a user's access requires confirmation.");
      return api<User>(`/users/${id}`, { method: "PATCH", body: patch, stepUpToken: token });
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["users"] }),
  });

  return (
    <Panel>
      <PanelHeader
        title="Users"
        meta="viewer: read-only · trader: operate & halt · admin: configure, escalate, resume"
        actions={
          <Button size="sm" variant="primary" onClick={() => setOpen(true)}>
            <UserPlus /> Add user
          </Button>
        }
      />
      {update.error ? (
        <PanelBody>
          <ErrorNote error={new Error(errorMessage(update.error))} />
        </PanelBody>
      ) : null}
      {users.data?.length ? (
        <Table>
          <thead>
            <tr>
              <Th>User</Th>
              <Th>Role</Th>
              <Th>MFA</Th>
              <Th>Last login</Th>
              <Th>Status</Th>
            </tr>
          </thead>
          <tbody>
            {users.data.map((u) => (
              <Tr key={u.id}>
                <Td>
                  <div className="font-medium">{u.full_name || u.email}</div>
                  <div className="text-[10.5px] text-dim">{u.email}</div>
                </Td>
                <Td>
                  <Select
                    value={u.role}
                    disabled={u.id === me.id}
                    onChange={(e) => update.mutate({ id: u.id, patch: { role: e.target.value as User["role"] } })}
                    className="h-6 max-w-[110px] text-[11.5px]"
                  >
                    <option value="viewer">viewer</option>
                    <option value="trader">trader</option>
                    <option value="admin">admin</option>
                  </Select>
                </Td>
                <Td>
                  <Badge tone={u.mfa_enabled ? "up" : "warn"}>{u.mfa_enabled ? "on" : "off"}</Badge>
                </Td>
                <Td className="num text-muted">{fmtDateTime(u.last_login_at)}</Td>
                <Td>
                  <Button size="sm" variant="ghost" disabled={u.id === me.id} onClick={() => update.mutate({ id: u.id, patch: { is_active: !u.is_active } })}>
                    {u.is_active ? "Active · deactivate" : "Inactive · activate"}
                  </Button>
                </Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      ) : (
        <Empty>{users.isLoading ? "Loading…" : "No users."}</Empty>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent title="Add user" description="Share the initial password through a secure channel; the user should change it at first sign-in.">
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate();
            }}
          >
            <Field label="Email">
              <Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
            </Field>
            <Field label="Full name">
              <Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Initial password" hint="12+ chars, 3 character classes">
                <Input type="password" autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required minLength={12} />
              </Field>
              <Field label="Role">
                <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                  <option value="viewer">viewer</option>
                  <option value="trader">trader</option>
                  <option value="admin">admin</option>
                </Select>
              </Field>
            </div>
            {create.error ? <p className="text-[12px] text-down">{errorMessage(create.error)}</p> : null}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={create.isPending}>
                Create user
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </Panel>
  );
}
