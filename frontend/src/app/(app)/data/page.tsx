"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RotateCcw, X } from "lucide-react";
import * as React from "react";

import { FeedHealthTable } from "@/components/feed-health-table";
import { PageBody, PageHeader } from "@/components/shell/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/input";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { hasRole, useUser } from "@/lib/auth";
import { fmtDate, fmtDateTime } from "@/lib/format";
import { useDisplayTz, useFeedHealth, useInstruments } from "@/lib/queries";
import type { IngestJob } from "@/lib/types";

const JOB_TONE: Record<string, "up" | "down" | "warn" | "info" | "neutral"> = {
  succeeded: "up",
  failed: "down",
  running: "info",
  pending: "neutral",
  cancel_requested: "warn",
  cancelled: "warn",
};
const ACTIVE = ["pending", "running", "cancel_requested"];

function isoDay(d: Date) {
  return d.toISOString().slice(0, 10);
}

export default function DataPage() {
  const user = useUser();
  const tz = useDisplayTz();
  const health = useFeedHealth();
  const instruments = useInstruments();
  const qc = useQueryClient();
  const jobs = useQuery({
    queryKey: ["ingest-jobs"],
    queryFn: () => api<IngestJob[]>("/market-data/ingest-jobs", { query: { limit: 50 } }),
    refetchInterval: (q) => ((q.state.data ?? []).some((j) => ACTIVE.includes(j.status)) ? 3_000 : 20_000),
  });
  // Imports end at the last complete UTC day.
  const [maxDay] = React.useState(() => isoDay(new Date(Date.now() - 86_400_000)));
  const [form, setForm] = React.useState(() => ({
    symbol: "XAUUSD",
    start: isoDay(new Date(Date.now() - 8 * 86_400_000)),
    end: isoDay(new Date(Date.now() - 86_400_000)),
    include_spread: true,
  }));
  const create = useMutation({
    mutationFn: () => api<IngestJob>("/market-data/ingest-jobs", { body: { ...form, source: "dukascopy" } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ingest-jobs"] }),
  });
  const retry = useMutation({
    // Days already stored are skipped, so a retry only fetches what is missing.
    mutationFn: (j: IngestJob) =>
      api<IngestJob>("/market-data/ingest-jobs", {
        body: {
          symbol: symbolOf(j.instrument_id),
          source: j.source,
          start: j.range_start.slice(0, 10),
          end: new Date(Date.parse(j.range_end) - 1).toISOString().slice(0, 10),
          include_spread: true,
        },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ingest-jobs"] }),
  });
  const cancel = useMutation({
    mutationFn: (id: string) => api<IngestJob>(`/market-data/ingest-jobs/${id}/cancel`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ingest-jobs"] }),
  });
  const symbolOf = (id: number) => instruments.data?.find((i) => i.id === id)?.symbol ?? `#${id}`;
  const canWrite = hasRole(user, "trader");

  return (
    <>
      <PageHeader title="Market Data" description="Historical imports, stored series and feed freshness. All timestamps are stored in UTC." />
      <PageBody>
        <div className="grid gap-3 xl:grid-cols-3">
          <Panel>
            <PanelHeader title="Import history" meta="Dukascopy public datafeed" />
            <PanelBody>
              <form
                className="space-y-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  create.mutate();
                }}
              >
                <Field label="Instrument">
                  <Select value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value })}>
                    {(instruments.data ?? []).map((i) => (
                      <option key={i.symbol} value={i.symbol}>
                        {i.symbol}
                        {i.data_source_symbols.dukascopy?.divisor_verified ? "" : " (scale unverified)"}
                      </option>
                    ))}
                  </Select>
                </Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="From (UTC day)">
                    <Input type="date" value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} />
                  </Field>
                  <Field label="To (UTC day)">
                    <Input type="date" value={form.end} max={maxDay} onChange={(e) => setForm({ ...form, end: e.target.value })} />
                  </Field>
                </div>
                <label className="flex items-center gap-2 text-[12px] text-muted">
                  <input type="checkbox" checked={form.include_spread} onChange={(e) => setForm({ ...form, include_spread: e.target.checked })} />
                  Also fetch ASK candles to record the spread (2× requests)
                </label>
                {create.error ? <p className="text-[12px] text-down">{errorMessage(create.error)}</p> : null}
                <Button type="submit" variant="primary" disabled={!canWrite || create.isPending} className="w-full">
                  <Download /> Queue import
                </Button>
                <p className="text-[10.5px] leading-relaxed text-dim">
                  Runs in the worker process. Minute candles are fetched one UTC day at a time and aggregated to M5–W1. The datafeed is
                  rate-limited, so requests are paced and retried; large ranges take time. Dukascopy prices are a reference feed and differ
                  slightly from any broker&apos;s quotes.
                </p>
              </form>
            </PanelBody>
          </Panel>

          <Panel className="xl:col-span-2">
            <PanelHeader title="Import jobs" />
            {jobs.data?.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Symbol</Th>
                    <Th>Range (UTC)</Th>
                    <Th>Status</Th>
                    <Th>Progress</Th>
                    <Th className="text-right">Rows</Th>
                    <Th>Created</Th>
                    <Th />
                  </tr>
                </thead>
                <tbody>
                  {jobs.data.map((j) => {
                    const p = j.progress as { days_done?: number; days_total?: number; current_day?: string };
                    return (
                      <Tr key={j.id}>
                        <Td className="font-medium">{symbolOf(j.instrument_id)}</Td>
                        <Td className="num whitespace-nowrap text-muted">
                          {/* range_end is exclusive (00:00 of the next day); show the last included day */}
                          {fmtDate(j.range_start)} → {fmtDate(new Date(Date.parse(j.range_end) - 1).toISOString())}
                        </Td>
                        <Td>
                          <Badge tone={JOB_TONE[j.status] ?? "neutral"}>{j.status}</Badge>
                          {j.error ? <div className="mt-0.5 max-w-[300px] text-[10.5px] break-all text-down">{j.error}</div> : null}
                        </Td>
                        <Td className="num whitespace-nowrap text-muted">
                          {p.days_total ? `${p.days_done ?? 0}/${p.days_total} days` : "—"}
                          {p.current_day && j.status === "running" ? <div className="text-[10.5px] text-dim">{p.current_day}</div> : null}
                        </Td>
                        <Td className="num text-right">{j.rows_written.toLocaleString()}</Td>
                        <Td className="num whitespace-nowrap text-muted">{fmtDateTime(j.created_at, tz)}</Td>
                        <Td className="text-right">
                          {(j.status === "pending" || j.status === "running") && canWrite ? (
                            <Button size="sm" variant="ghost" onClick={() => cancel.mutate(j.id)}>
                              <X /> Cancel
                            </Button>
                          ) : null}
                          {(j.status === "failed" || j.status === "cancelled") && canWrite ? (
                            <Button size="sm" variant="ghost" onClick={() => retry.mutate(j)} disabled={retry.isPending} title="Fetch only the missing days">
                              <RotateCcw /> Retry
                            </Button>
                          ) : null}
                        </Td>
                      </Tr>
                    );
                  })}
                </tbody>
              </Table>
            ) : (
              <Empty>{jobs.isLoading ? "Loading…" : "No imports yet."}</Empty>
            )}
          </Panel>
        </div>

        <Panel>
          <PanelHeader title="Feed health" meta="Live quotes are stale after 15 s while the market is open; stale data blocks new trades." />
          <FeedHealthTable rows={health.data} tz={tz} />
        </Panel>

        <Panel>
          <PanelHeader title="Sources" />
          <PanelBody className="grid gap-3 text-[12px] leading-relaxed text-muted md:grid-cols-3">
            <div>
              <div className="mb-1 font-medium text-fg">Dukascopy (historical)</div>
              Free public datafeed of minute candles and ticks. Used for research and backtests. Not a broker price; no SLA.
            </div>
            <div>
              <div className="mb-1 font-medium text-fg">MT5 bridge (live)</div>
              Bid/ask from your broker&apos;s terminal, polled by the worker. This is the price that will be used for execution.
            </div>
            <div>
              <div className="mb-1 font-medium text-fg">TradingView</div>
              Alerts arrive as webhooks and are stored as untrusted signals. TradingView does not provide a market-data API to this
              platform.
            </div>
          </PanelBody>
        </Panel>
      </PageBody>
    </>
  );
}
