"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plug, Plus, RefreshCw } from "lucide-react";
import * as React from "react";

import { ErrorNote, PageBody, PageHeader } from "@/components/shell/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/card";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/input";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { ageSeconds, useNow } from "@/lib/clock";
import { hasRole, useUser } from "@/lib/auth";
import { fmtAge, fmtDateTime, fmtNum } from "@/lib/format";
import { useBrokers, useDisplayTz } from "@/lib/queries";
import { useStepUp } from "@/lib/stepup";
import type { BrokerConnection } from "@/lib/types";

interface BrokerSymbol {
  broker_symbol: string;
  instrument_id: number | null;
  description: string | null;
  digits: number;
  contract_size: number;
  volume_min: number;
  volume_max: number;
  volume_step: number;
  currency_profit: string | null;
  trade_mode: string | null;
  stops_level: number | null;
  spread_points: number | null;
  synced_at: string;
}

const STATUS_TONE: Record<BrokerConnection["status"], "up" | "down" | "warn" | "neutral"> = {
  connected: "up",
  error: "down",
  degraded: "warn",
  disconnected: "warn",
  unknown: "neutral",
};

export default function BrokersPage() {
  const user = useUser();
  const tz = useDisplayTz();
  const brokers = useBrokers();
  const now = useNow();
  const [selected, setSelected] = React.useState<string | null>(null);
  const current = brokers.data?.find((b) => b.id === selected) ?? brokers.data?.[0];

  return (
    <>
      <PageHeader
        title="Broker Connections"
        description="MT5 terminals (including Exness accounts) reached through the read-only Windows bridge. Order placement is not implemented in Phase 1."
        actions={hasRole(user, "admin") ? <AddConnection /> : null}
      />
      <PageBody>
        <Panel>
          <PanelHeader title="Connections" />
          {brokers.data?.length ? (
            <Table>
              <thead>
                <tr>
                  <Th>Name</Th>
                  <Th>Env</Th>
                  <Th>Account</Th>
                  <Th>Status</Th>
                  <Th className="text-right">Latency</Th>
                  <Th>Heartbeat</Th>
                  <Th />
                </tr>
              </thead>
              <tbody>
                {brokers.data.map((b) => (
                  <Tr key={b.id} className={b.id === current?.id ? "bg-hover/50" : "cursor-pointer"} onClick={() => setSelected(b.id)}>
                    <Td>
                      <div className="font-medium">{b.name}</div>
                      <div className="text-[10.5px] text-dim">{b.broker_name || b.adapter}</div>
                    </Td>
                    <Td>
                      <Badge tone={b.environment === "live" ? "down" : "info"}>{b.environment}</Badge>
                    </Td>
                    <Td className="num text-muted">
                      {b.account_login ?? "—"} {b.account_server ? `@ ${b.account_server}` : ""}
                      {b.account_trade_mode ? <div className="text-[10.5px] text-dim">reports: {b.account_trade_mode}</div> : null}
                    </Td>
                    <Td>
                      <Badge tone={STATUS_TONE[b.status]}>{b.is_enabled ? b.status : "disabled"}</Badge>
                      {b.status_detail ? <div className="mt-0.5 max-w-[320px] text-[10.5px] text-dim">{b.status_detail}</div> : null}
                    </Td>
                    <Td className="num text-right text-muted">{b.last_latency_ms != null ? `${fmtNum(b.last_latency_ms, 0)} ms` : "—"}</Td>
                    <Td className="num text-muted">
                      {b.last_heartbeat_at ? `${fmtAge(ageSeconds(b.last_heartbeat_at, now))} ago` : "never"}
                    </Td>
                    <Td className="text-right">
                      <TestButton id={b.id} disabled={!hasRole(user, "trader")} />
                    </Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
          ) : (
            <Empty>
              {brokers.isLoading ? "Loading…" : "No broker connections. Install the MT5 bridge on the Windows host running your terminal, then add it here."}
            </Empty>
          )}
        </Panel>
        {current ? <SymbolsPanel connection={current} tz={tz} canSync={hasRole(user, "trader")} /> : null}
        <Panel>
          <PanelHeader title="How the connection works" />
          <PanelBody className="space-y-1.5 text-[12px] leading-relaxed text-muted">
            <p>
              Exness and other MT5 brokers expose no general REST trading API to this platform; access is through the official MetaTrader5
              Python package, which only runs on Windows next to a logged-in terminal. The bridge in <code className="text-fg">bridge/mt5</code>{" "}
              wraps it as a token-protected, read-only HTTP service.
            </p>
            <p>
              The bridge token is encrypted at rest (AES-256-GCM) and never returned to the browser. A connection declared <b>demo</b> that
              reports a real account (or the reverse) is blocked as an environment mismatch.
            </p>
          </PanelBody>
        </Panel>
      </PageBody>
    </>
  );
}

function TestButton({ id, disabled }: { id: string; disabled: boolean }) {
  const qc = useQueryClient();
  const test = useMutation({
    mutationFn: () => api<BrokerConnection>(`/brokers/${id}/test`, { method: "POST" }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["brokers"] }),
  });
  return (
    <Button
      size="sm"
      disabled={disabled || test.isPending}
      onClick={(e) => {
        e.stopPropagation();
        test.mutate();
      }}
      title={test.error ? errorMessage(test.error) : "Run a health check now"}
    >
      <Plug /> {test.isPending ? "Testing…" : "Test"}
    </Button>
  );
}

function SymbolsPanel({ connection, tz, canSync }: { connection: BrokerConnection; tz: string; canSync: boolean }) {
  const qc = useQueryClient();
  const symbols = useQuery({
    queryKey: ["broker-symbols", connection.id],
    queryFn: () => api<BrokerSymbol[]>(`/brokers/${connection.id}/symbols`),
  });
  const sync = useMutation({
    mutationFn: () => api<Record<string, unknown>>(`/brokers/${connection.id}/sync-symbols`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["broker-symbols", connection.id] }),
  });
  const mapped = (symbols.data ?? []).filter((s) => s.instrument_id !== null);
  return (
    <Panel>
      <PanelHeader
        title={`Symbols · ${connection.name}`}
        meta={symbols.data?.length ? `${mapped.length} mapped to platform instruments · synced ${fmtDateTime(symbols.data[0]?.synced_at, tz)}` : undefined}
        actions={
          <Button size="sm" onClick={() => sync.mutate()} disabled={!canSync || sync.isPending || connection.status !== "connected"}>
            <RefreshCw /> {sync.isPending ? "Syncing…" : "Sync from terminal"}
          </Button>
        }
      />
      {sync.error ? (
        <PanelBody>
          <ErrorNote error={new Error(errorMessage(sync.error))} />
        </PanelBody>
      ) : null}
      {mapped.length ? (
        <Table>
          <thead>
            <tr>
              <Th>Broker symbol</Th>
              <Th>Description</Th>
              <Th className="text-right">Digits</Th>
              <Th className="text-right">Contract</Th>
              <Th className="text-right">Volume min / step / max</Th>
              <Th className="text-right">Stops level</Th>
              <Th className="text-right">Spread (pts)</Th>
              <Th>Trade mode</Th>
            </tr>
          </thead>
          <tbody>
            {mapped.map((s) => (
              <Tr key={s.broker_symbol}>
                <Td className="font-medium">{s.broker_symbol}</Td>
                <Td className="max-w-[240px] truncate text-muted">{s.description}</Td>
                <Td className="num text-right">{s.digits}</Td>
                <Td className="num text-right">{s.contract_size}</Td>
                <Td className="num text-right">
                  {s.volume_min} / {s.volume_step} / {s.volume_max}
                </Td>
                <Td className="num text-right">{s.stops_level ?? "—"}</Td>
                <Td className="num text-right">{s.spread_points ?? "—"}</Td>
                <Td className="text-muted">{s.trade_mode ?? "—"}</Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      ) : (
        <Empty>{symbols.isLoading ? "Loading…" : "No symbols synced yet. Sync once the connection test passes."}</Empty>
      )}
    </Panel>
  );
}

function AddConnection() {
  const [open, setOpen] = React.useState(false);
  const [form, setForm] = React.useState({ name: "", environment: "demo", broker_name: "Exness", bridge_url: "http://", bridge_token: "", day_boundary: "UTC" });
  const stepUp = useStepUp();
  const qc = useQueryClient();
  const create = useMutation({
    mutationFn: async () => {
      const token = await stepUp("Adding a broker connection stores an encrypted credential.");
      return api<BrokerConnection>("/brokers", { body: form, stepUpToken: token });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["brokers"] });
      setOpen(false);
      setForm((f) => ({ ...f, bridge_token: "" }));
    },
  });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });

  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>
        <Plus /> Add connection
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent title="Add MT5 bridge connection" description="The bridge must already be running next to the MT5 terminal.">
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate();
            }}
          >
            <div className="grid grid-cols-2 gap-3">
              <Field label="Name">
                <Input value={form.name} onChange={set("name")} required minLength={2} placeholder="Exness demo" />
              </Field>
              <Field label="Environment">
                <Select value={form.environment} onChange={set("environment")}>
                  <option value="demo">demo</option>
                  <option value="live">live</option>
                </Select>
              </Field>
              <Field label="Broker">
                <Input value={form.broker_name} onChange={set("broker_name")} />
              </Field>
              <Field label="Server day boundary" hint="UTC or NY_CLOSE">
                <Select value={form.day_boundary} onChange={set("day_boundary")}>
                  <option>UTC</option>
                  <option>NY_CLOSE</option>
                </Select>
              </Field>
            </div>
            <Field label="Bridge URL" hint="Private address in production, e.g. http://10.0.0.5:8710">
              <Input value={form.bridge_url} onChange={set("bridge_url")} required />
            </Field>
            <Field label="Bridge token" hint="BRIDGE_TOKEN from the bridge's .env; at least 24 characters. Encrypted at rest.">
              <Input type="password" autoComplete="off" value={form.bridge_token} onChange={set("bridge_token")} required minLength={24} />
            </Field>
            {form.environment === "live" ? (
              <p className="rounded-sm border border-warn/40 bg-warn-dim px-2.5 py-2 text-[12px] text-warn">
                A live connection is read-only in Phase 1. Live autonomous trading also needs ALLOW_LIVE_TRADING on the server and every
                engine gate.
              </p>
            ) : null}
            {create.error ? <p className="text-[12px] text-down">{errorMessage(create.error)}</p> : null}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={create.isPending}>
                Save connection
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
