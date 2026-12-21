"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { FeedHealthTable } from "@/components/feed-health-table";
import { NotIntegrated, PageBody, PageHeader } from "@/components/shell/page";
import { Badge, Dot } from "@/components/ui/badge";
import { Panel, PanelBody, PanelHeader, Stat } from "@/components/ui/card";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { api, ApiError } from "@/lib/api";
import { hasRole, useUser } from "@/lib/auth";
import { fmtDateTime, fmtNum, fmtSigned, fmtTime, MODE_LABEL } from "@/lib/format";
import { useBrokers, useDisplayTz, useFeedHealth, useSystemStatus } from "@/lib/queries";
import type { AccountOverview, AuditEntry, SessionsNow } from "@/lib/types";

export default function OverviewPage() {
  const user = useUser();
  const tz = useDisplayTz();
  const status = useSystemStatus();
  const brokers = useBrokers();
  const health = useFeedHealth();
  const primary = (brokers.data ?? []).find((b) => b.is_enabled && b.status === "connected");

  const account = useQuery({
    queryKey: ["account", primary?.id],
    queryFn: () => api<AccountOverview>(`/brokers/${primary!.id}/account`),
    enabled: !!primary,
    refetchInterval: 15_000,
  });
  const sessions = useQuery({
    queryKey: ["sessions-now", tz],
    queryFn: () => api<SessionsNow>("/sessions/now", { query: { tz } }),
    refetchInterval: 60_000,
  });
  const audit = useQuery({
    queryKey: ["audit", "recent"],
    queryFn: () => api<{ items: AuditEntry[] }>("/audit", { query: { limit: 8 } }),
    enabled: hasRole(user, "trader"),
    refetchInterval: 30_000,
  });

  const s = status.data;
  const latest = account.data?.latest;
  const pnlTone = (v: number | null | undefined) => (v == null ? "muted" : v > 0 ? "up" : v < 0 ? "down" : undefined);

  return (
    <>
      <PageHeader title="Overview" description="System state, account, sessions and data health. Every figure comes from a live system or is marked unavailable." />
      <PageBody>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Panel>
            <PanelBody>
              <Stat
                label="Operating mode"
                value={s ? MODE_LABEL[s.operating_mode] : "—"}
                sub={s?.mode_changed_at ? `since ${fmtDateTime(s.mode_changed_at, tz)}` : "default"}
              />
            </PanelBody>
          </Panel>
          <Panel>
            <PanelBody>
              <Stat
                label="Trading"
                value={s ? (s.trading_halted ? "Halted" : "Not halted") : "—"}
                tone={s?.trading_halted ? "down" : undefined}
                sub={s?.trading_halted ? s.halt_reason : "No execution engine yet: no orders are placed"}
              />
            </PanelBody>
          </Panel>
          <Panel>
            <PanelBody>
              <Stat
                label="Live trading (env)"
                value={s ? (s.live_trading_allowed_by_env ? "Allowed" : "Disabled") : "—"}
                tone={s?.live_trading_allowed_by_env ? "warn" : "muted"}
                sub="ALLOW_LIVE_TRADING server flag"
              />
            </PanelBody>
          </Panel>
          <Panel>
            <PanelBody>
              <Stat
                label="Broker"
                value={primary ? primary.name : brokers.data?.length ? "Not connected" : "None configured"}
                tone={primary ? undefined : "muted"}
                sub={primary ? `${primary.environment.toUpperCase()} · ${primary.account_server ?? ""} · ${primary.last_latency_ms ?? "—"} ms` : "Add an MT5 bridge under Broker Connections"}
              />
            </PanelBody>
          </Panel>
        </div>

        <div className="grid gap-3 xl:grid-cols-3">
          <Panel className="xl:col-span-2">
            <PanelHeader
              title="Account"
              meta={latest ? `${primary?.name} · snapshot ${fmtTime(latest.ts, tz, true)}${account.data?.stale ? " · STALE" : ""}` : undefined}
            />
            <PanelBody>
              {!primary ? (
                <Empty>
                  No connected broker. Balance, equity and P&amp;L appear only from a real broker connection —{" "}
                  <Link href="/brokers" className="text-accent hover:underline">
                    configure one
                  </Link>
                  .
                </Empty>
              ) : account.error ? (
                <Empty>{account.error instanceof ApiError ? account.error.message : "Account unavailable"}</Empty>
              ) : !latest ? (
                <Empty>Waiting for the first account snapshot…</Empty>
              ) : (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
                    <Stat label={`Balance · ${latest.currency}`} value={fmtNum(latest.balance)} />
                    <Stat label="Equity" value={fmtNum(latest.equity)} />
                    <Stat label="Floating P&L" value={fmtSigned(latest.floating_profit)} tone={pnlTone(latest.floating_profit)} />
                    <Stat label="Free margin" value={fmtNum(latest.free_margin)} />
                    <Stat label="Margin level" value={latest.margin_level ? `${fmtNum(latest.margin_level, 0)}%` : "—"} />
                  </div>
                  <div className="grid grid-cols-2 gap-4 border-t border-line pt-3 md:grid-cols-4">
                    {account.data?.windows.map((w) => (
                      <Stat
                        key={w.label}
                        label={`${w.label} P&L`}
                        value={w.change == null ? "Insufficient history" : fmtSigned(w.change)}
                        tone={pnlTone(w.change)}
                        sub={w.change_pct == null ? `needs a snapshot before ${fmtDateTime(w.start, tz)}` : `${fmtSigned(w.change_pct)}%`}
                      />
                    ))}
                    <Stat
                      label="Drawdown from peak"
                      value={account.data?.drawdown?.current_pct == null ? "—" : `${fmtNum(account.data.drawdown.current_pct)}%`}
                      tone={account.data?.drawdown?.current_pct ? "down" : "muted"}
                      sub={account.data?.drawdown?.note}
                    />
                  </div>
                </div>
              )}
            </PanelBody>
          </Panel>

          <Panel>
            <PanelHeader title="Sessions" meta={tz} />
            <PanelBody className="space-y-2">
              {sessions.data ? (
                <>
                  <div className="flex flex-wrap gap-1.5">
                    {sessions.data.active_sessions.length ? (
                      sessions.data.active_sessions.map((n) => (
                        <Badge key={n} tone="accent">
                          {n.replaceAll("_", " ")}
                        </Badge>
                      ))
                    ) : (
                      <span className="text-[12px] text-dim">No major session open</span>
                    )}
                    {sessions.data.active_kill_zones.map((n) => (
                      <Badge key={n} tone="warn">
                        KZ {n.replaceAll("_", " ")}
                      </Badge>
                    ))}
                  </div>
                  <Table>
                    <tbody>
                      {sessions.data.windows
                        .filter((w) => w.kind === "session")
                        .slice(0, 8)
                        .map((w) => (
                          <Tr key={`${w.name}-${w.start}`}>
                            <Td className="flex items-center gap-2 capitalize">
                              <Dot tone={w.active ? "up" : "neutral"} />
                              {w.name.replaceAll("_", " ")}
                            </Td>
                            <Td className="num text-right text-muted">
                              {fmtDateTime(w.start, tz)} – {fmtTime(w.end, tz)}
                            </Td>
                          </Tr>
                        ))}
                    </tbody>
                  </Table>
                  <p className="text-[10.5px] text-dim">Exchange and bank holidays are not modelled yet.</p>
                </>
              ) : (
                <Empty>Loading…</Empty>
              )}
            </PanelBody>
          </Panel>
        </div>

        <div className="grid gap-3 xl:grid-cols-3">
          <Panel className="xl:col-span-2">
            <PanelHeader title="Market data health" meta="Stale data blocks new trades" actions={<Link href="/data" className="text-[11px] text-accent hover:underline">Manage</Link>} />
            <FeedHealthTable rows={health.data} tz={tz} compact />
          </Panel>
          <Panel>
            <PanelHeader title="Mode gates" meta="What each mode still needs" />
            <PanelBody className="space-y-2">
              {s?.mode_gates.map((g) => (
                <div key={g.mode} className="text-[12px]">
                  <div className="flex items-center gap-2">
                    <Dot tone={g.mode === s.operating_mode ? "info" : g.allowed ? "up" : "neutral"} />
                    <span className={g.mode === s.operating_mode ? "text-fg" : "text-muted"}>{MODE_LABEL[g.mode]}</span>
                    {g.mode === s.operating_mode ? <Badge tone="info">current</Badge> : null}
                  </div>
                  {g.reasons.length ? (
                    <ul className="mt-0.5 ml-3.5 list-disc pl-3 text-[11px] text-dim">
                      {g.reasons.map((r) => (
                        <li key={r}>{r}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ))}
            </PanelBody>
          </Panel>
        </div>

        <div className="grid gap-3 xl:grid-cols-3">
          <Panel className="xl:col-span-2">
            <PanelHeader title="Recent audit events" actions={<Link href="/audit" className="text-[11px] text-accent hover:underline">All</Link>} />
            {hasRole(user, "trader") ? (
              audit.data?.items.length ? (
                <Table>
                  <thead>
                    <tr>
                      <Th>Time</Th>
                      <Th>Actor</Th>
                      <Th>Action</Th>
                      <Th>Outcome</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {audit.data.items.map((a) => (
                      <Tr key={a.id}>
                        <Td className="num text-muted">{fmtDateTime(a.occurred_at, tz, true)}</Td>
                        <Td className="max-w-[180px] truncate">{a.actor_label ?? a.actor_type}</Td>
                        <Td className="font-mono text-[11.5px]">{a.action}</Td>
                        <Td>
                          <Badge tone={a.outcome === "success" ? "up" : a.outcome === "denied" ? "warn" : "down"}>{a.outcome}</Badge>
                        </Td>
                      </Tr>
                    ))}
                  </tbody>
                </Table>
              ) : (
                <Empty>{audit.isLoading ? "Loading…" : "No events yet."}</Empty>
              )
            ) : (
              <Empty>Audit log requires the trader role.</Empty>
            )}
          </Panel>
          <Panel>
            <PanelHeader title="Intelligence" />
            <PanelBody className="space-y-2">
              <NotIntegrated phase={4} what="Next high-impact economic event">
                Needs a licensed economic-calendar provider. Until then, the news-protection filter cannot run and autonomous
                modes stay locked.
              </NotIntegrated>
              <NotIntegrated phase={3} what="AI market bias, setup score and strategy status" />
              <NotIntegrated phase={5} what="Open risk, exposure and correlation limits" />
            </PanelBody>
          </Panel>
        </div>
      </PageBody>
    </>
  );
}
