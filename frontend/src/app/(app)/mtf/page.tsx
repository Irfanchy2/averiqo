"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, ShieldCheck } from "lucide-react";
import * as React from "react";

import { ErrorNote, PageBody, PageHeader } from "@/components/shell/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Panel, PanelBody, PanelHeader, Stat } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import {
  biasTone,
  type MtfAnalysis,
  REGIME_LABEL,
  regimeTone,
  type SnapshotSummary,
  type SnapshotVerification,
  type TimeframeStatus,
  useMtf,
} from "@/lib/analysis";
import { api, errorMessage } from "@/lib/api";
import { hasRole, useUser } from "@/lib/auth";
import { fmtDateTime, fmtNum } from "@/lib/format";
import { useDisplayTz, useInstruments } from "@/lib/queries";
import { cn } from "@/lib/utils";

/** `datetime-local` values are read as UTC so the instant is unambiguous whatever the display zone. */
function toUtcIso(local: string): string | null {
  if (!local) return null;
  const t = Date.parse(`${local}:00Z`);
  return Number.isNaN(t) ? null : new Date(t).toISOString();
}

export default function MtfPage() {
  const tz = useDisplayTz();
  const user = useUser();
  const instruments = useInstruments();
  const [symbol, setSymbol] = React.useState("XAUUSD");
  const [source, setSource] = React.useState("dukascopy");
  const [draft, setDraft] = React.useState("");
  const [asOf, setAsOf] = React.useState<string | null>(null);
  const [selected, setSelected] = React.useState<string>("H1");

  const sources = useQuery({
    queryKey: ["sources", symbol],
    queryFn: () => api<{ series: { source: string }[] }>("/market-data/sources", { query: { symbol } }),
  });
  const sourceNames = [...new Set((sources.data?.series ?? []).map((s) => s.source))];
  const mtf = useMtf(symbol, source, asOf);
  const instrument = instruments.data?.find((i) => i.symbol === symbol);
  const digits = instrument?.digits ?? 2;
  const data = mtf.data;
  const row = data?.timeframes.find((t) => t.timeframe === selected);

  return (
    <>
      <PageHeader
        title="Multi-Timeframe Analysis"
        description="Top-down W1 → M1 read computed only from candles that had closed by the as-of time. Informational: it is not a trade signal."
      />
      <PageBody>
        <Panel>
          <PanelBody className="flex flex-wrap items-end gap-3">
            <label className="space-y-1">
              <span className="label block">Instrument</span>
              <Select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-[150px]">
                {(instruments.data ?? []).map((i) => (
                  <option key={i.symbol}>{i.symbol}</option>
                ))}
              </Select>
            </label>
            <label className="space-y-1">
              <span className="label block">Source</span>
              <Select value={source} onChange={(e) => setSource(e.target.value)} className="w-[150px]">
                {(sourceNames.length ? sourceNames : ["dukascopy"]).map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </Select>
            </label>
            <label className="space-y-1">
              <span className="label block">As of (UTC)</span>
              <Input type="datetime-local" value={draft} onChange={(e) => setDraft(e.target.value)} className="w-[200px]" />
            </label>
            <Button variant="default" onClick={() => setAsOf(toUtcIso(draft))} disabled={!draft}>
              Analyse at time
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setDraft("");
                setAsOf(null);
              }}
              disabled={asOf === null}
            >
              Back to live
            </Button>
            <div className="ml-auto text-right text-[11px] text-dim">
              {asOf ? <Badge tone="info">point in time</Badge> : <Badge tone="accent">live · refreshes every 60 s</Badge>}
              <div className="mt-1">{data ? `as of ${fmtDateTime(data.as_of, tz, true)}` : null}</div>
            </div>
          </PanelBody>
        </Panel>

        {mtf.error ? <ErrorNote error={new Error(errorMessage(mtf.error))} /> : null}
        {!data ? (
          <Panel>
            <PanelBody>
              <Empty>{mtf.isLoading ? "Analysing…" : "No analysis yet."}</Empty>
            </PanelBody>
          </Panel>
        ) : (
          <>
            <Summary data={data} />
            {data.warnings.length ? (
              <div className="rounded-sm border border-warn/40 bg-warn-dim px-3 py-2 text-[11.5px] text-warn">
                <div className="font-medium">Data warnings</div>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  {data.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            <Matrix data={data} digits={digits} tz={tz} selected={selected} onSelect={setSelected} />
            {row ? (
              <div className="grid gap-3 xl:grid-cols-3">
                <RegimePanel row={row} digits={digits} />
                <LevelsPanel row={row} digits={digits} tz={tz} />
                <IndicatorsPanel row={row} digits={digits} />
              </div>
            ) : null}
            <div className="grid gap-3 2xl:grid-cols-2">
              <PivotsPanel data={data} digits={digits} tz={tz} />
              <SnapshotsPanel symbol={symbol} source={source} asOf={data.as_of} canCreate={hasRole(user, "trader")} tz={tz} />
            </div>
          </>
        )}
      </PageBody>
    </>
  );
}

function Summary({ data }: { data: MtfAnalysis }) {
  const al = data.alignment;
  return (
    <Panel>
      <PanelBody className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <Stat
          label="Alignment score"
          value={al.score === null ? "—" : fmtNum(al.score, 0)}
          sub="-100 bearish … +100 bullish"
          tone={al.direction === "bullish" ? "up" : al.direction === "bearish" ? "down" : "muted"}
        />
        <Stat label="Direction" value={al.direction} sub={al.aligned ? "every usable timeframe agrees" : `${al.conflicting.length} conflicting`} />
        <Stat label="Timeframes used" value={`${al.used.length} / ${al.used.length + al.missing.length}`} sub={al.missing.length ? `missing ${al.missing.join(", ")}` : "all"} />
        <Stat label="Market" value={data.market_open ? "open" : "closed"} sub="reference hours template" tone={data.market_open ? "up" : "muted"} />
        <Stat label="Engine" value={data.engine_version} sub={`params ${data.params_hash.slice(0, 10)}`} />
        <Stat label="Input fingerprint" value={data.input_fingerprint.slice(0, 12)} sub="hash of every candle used" />
      </PanelBody>
    </Panel>
  );
}

function Matrix({
  data,
  digits,
  tz,
  selected,
  onSelect,
}: {
  data: MtfAnalysis;
  digits: number;
  tz: string;
  selected: string;
  onSelect: (tf: string) => void;
}) {
  return (
    <Panel>
      <PanelHeader title="Alignment matrix" meta="select a row for its levels and regime detail" />
      <div className="overflow-x-auto">
        <Table>
          <thead>
            <Tr>
              <Th>TF</Th>
              <Th>Status</Th>
              <Th>Bias</Th>
              <Th>Structure</Th>
              <Th>EMA</Th>
              <Th>Regime</Th>
              <Th>Zone</Th>
              <Th>Last break</Th>
              <Th className="text-right">Close</Th>
              <Th className="text-right">RSI</Th>
              <Th className="text-right">ADX</Th>
              <Th>Known at</Th>
            </Tr>
          </thead>
          <tbody>
            {data.timeframes.map((t) => {
              const a = t.analysis;
              const lb = a.structure.last_break;
              const dr = a.structure.dealing_range;
              const usable = t.status === "ok";
              return (
                <Tr
                  key={t.timeframe}
                  onClick={() => onSelect(t.timeframe)}
                  className={cn("cursor-pointer", selected === t.timeframe && "bg-hover")}
                  aria-selected={selected === t.timeframe}
                >
                  <Td className="num font-semibold">{t.timeframe}</Td>
                  <Td>
                    <Badge tone={t.status === "ok" ? (t.stale ? "warn" : "up") : "neutral"}>
                      {t.status === "ok" ? (t.stale ? "stale" : "ok") : t.status === "no_data" ? "no data" : "insufficient"}
                    </Badge>
                    <span className="num ml-1.5 text-[10.5px] text-dim">{a.bars}</span>
                  </Td>
                  <Td>
                    {usable ? (
                      <Badge tone={biasTone(a.bias.bias)}>
                        {a.bias.bias}
                        {a.bias.strength === "strong" ? " ●" : a.bias.strength === "weak" ? " ○" : ""}
                      </Badge>
                    ) : (
                      <span className="text-dim">—</span>
                    )}
                  </Td>
                  <Td className={cn(biasTone(a.structure.trend) === "up" ? "text-up" : biasTone(a.structure.trend) === "down" ? "text-down" : "text-dim")}>
                    {a.structure.trend}
                  </Td>
                  <Td className={cn(a.bias.ema === "bullish" ? "text-up" : a.bias.ema === "bearish" ? "text-down" : "text-dim")}>{a.bias.ema}</Td>
                  <Td>
                    <Badge tone={regimeTone(a.regime.label)}>{REGIME_LABEL[a.regime.label]}</Badge>
                  </Td>
                  <Td className="whitespace-nowrap">{dr ? `${dr.zone} ${Math.round(dr.position * 100)}%` : "—"}</Td>
                  <Td className="whitespace-nowrap">
                    {lb ? (
                      <span className={lb.direction === "bullish" ? "text-up" : "text-down"}>
                        {lb.kind} {lb.direction === "bullish" ? "↑" : "↓"} <span className="num">{fmtNum(lb.level, digits)}</span>
                      </span>
                    ) : (
                      <span className="text-dim">—</span>
                    )}
                  </Td>
                  <Td className="num text-right">{fmtNum(a.close, digits)}</Td>
                  <Td className="num text-right">{fmtNum(a.indicators.rsi, 1)}</Td>
                  <Td className="num text-right">{fmtNum(a.indicators.adx, 1)}</Td>
                  <Td className="whitespace-nowrap text-[11px] text-muted">{fmtDateTime(a.known_at, tz)}</Td>
                </Tr>
              );
            })}
          </tbody>
        </Table>
      </div>
      <p className="border-t border-line px-3 py-2 text-[10.5px] leading-snug text-dim">
        Bias combines BOS/CHoCH structure with the EMA {"20/50"} order: ● both agree, ○ one neutral, neutral when they disagree. Weights W1 4 · D1 3 ·
        H4 3 · H1 2 · M15 2 · M5 1 · M1 1. Timeframes without enough closed candles are excluded, never estimated.
      </p>
    </Panel>
  );
}

function RegimePanel({ row, digits }: { row: TimeframeStatus; digits: number }) {
  const r = row.analysis.regime;
  const m = r.metrics;
  return (
    <Panel>
      <PanelHeader title={`${row.timeframe} regime`} actions={<Badge tone={regimeTone(r.label)}>{REGIME_LABEL[r.label]}</Badge>} />
      <PanelBody className="space-y-2 text-[12px]">
        <ul className="list-disc space-y-0.5 pl-4 text-[11.5px] text-muted">
          {r.reasons.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
        <div className="grid grid-cols-2 gap-x-4 gap-y-1">
          <KV k="ADX" v={fmtNum(m.adx, 1)} />
          <KV k="+DI / -DI" v={`${fmtNum(m.plus_di, 1)} / ${fmtNum(m.minus_di, 1)}`} />
          <KV k="ATR" v={fmtNum(m.atr, digits)} />
          <KV k="ATR ratio" v={fmtNum(m.atr_ratio, 2)} />
          <KV k="Volume ratio" v={m.volume_ratio === null ? "n/a" : fmtNum(m.volume_ratio, 2)} />
          <KV k="Spread / ATR" v={m.spread_to_atr === null ? "n/a" : fmtNum(m.spread_to_atr, 2)} />
        </div>
        {r.flags.length > 1 ? <p className="text-[10.5px] text-dim">Also flagged: {r.flags.filter((f) => f !== r.label).map((f) => REGIME_LABEL[f]).join(", ")}</p> : null}
      </PanelBody>
    </Panel>
  );
}

function LevelsPanel({ row, digits, tz }: { row: TimeframeStatus; digits: number; tz: string }) {
  const act = row.analysis.active;
  const items: { k: string; v: string; sub: string; tone: string }[] = [
    ...act.liquidity_above.map((s) => ({ k: "Buy-side liquidity", v: fmtNum(s.price, digits), sub: fmtDateTime(s.time, tz), tone: "text-muted" })),
    ...act.liquidity_below.map((s) => ({ k: "Sell-side liquidity", v: fmtNum(s.price, digits), sub: fmtDateTime(s.time, tz), tone: "text-muted" })),
    ...act.equal_levels.map((e) => ({
      k: e.kind === "equal_highs" ? "Equal highs" : "Equal lows",
      v: fmtNum(e.level, digits),
      sub: `±${fmtNum(e.tolerance, digits)}`,
      tone: "text-warn",
    })),
    ...act.order_blocks.map((o) => ({
      k: `${o.direction === "bullish" ? "Bull" : "Bear"} OB${o.mitigated_at ? " · mitigated" : ""}`,
      v: `${fmtNum(o.bottom, digits)} – ${fmtNum(o.top, digits)}`,
      sub: fmtDateTime(o.time, tz),
      tone: o.direction === "bullish" ? "text-up" : "text-down",
    })),
    ...act.fair_value_gaps.map((g) => ({
      k: `${g.direction === "bullish" ? "Bull" : "Bear"} FVG${g.touched_at ? " · entered" : ""}`,
      v: `${fmtNum(g.bottom, digits)} – ${fmtNum(g.top, digits)}`,
      sub: `CE ${fmtNum(g.ce, digits)}`,
      tone: "text-info",
    })),
    ...act.msnr_levels.map((l) => ({
      k: `MSNR ${l.kind} · ${l.touched_at ? "tested" : "fresh"}`,
      v: fmtNum(l.price, digits),
      sub: fmtDateTime(l.time, tz),
      tone: l.kind === "A" ? "text-down" : "text-up",
    })),
  ];
  return (
    <Panel>
      <PanelHeader title={`${row.timeframe} live levels`} meta="untraded · not invalidated · not filled · not broken" />
      <PanelBody className="max-h-[300px] space-y-1 overflow-y-auto text-[12px]">
        {items.length ? (
          items.map((it, i) => (
            <div key={`${it.k}-${i}`} className="flex items-baseline justify-between gap-3">
              <span className={cn("truncate", it.tone)}>{it.k}</span>
              <span className="shrink-0 text-right whitespace-nowrap">
                <span className="num">{it.v}</span>
                <span className="ml-2 text-[10.5px] text-dim">{it.sub}</span>
              </span>
            </div>
          ))
        ) : (
          <Empty>No active levels on this timeframe.</Empty>
        )}
      </PanelBody>
    </Panel>
  );
}

function IndicatorsPanel({ row, digits }: { row: TimeframeStatus; digits: number }) {
  const v = row.analysis.indicators;
  return (
    <Panel>
      <PanelHeader title={`${row.timeframe} indicators`} meta={row.analysis.vwap_anchor ? `VWAP anchored per ${row.analysis.vwap_anchor.replace("_", " ")}` : undefined} />
      <PanelBody className="grid grid-cols-2 gap-x-4 gap-y-1 text-[12px]">
        <KV k="EMA 20" v={fmtNum(v.ema_fast, digits)} />
        <KV k="EMA 50" v={fmtNum(v.ema_slow, digits)} />
        <KV k="EMA 200" v={fmtNum(v.ema_trend, digits)} />
        <KV k="VWAP" v={fmtNum(v.vwap, digits)} />
        <KV k="RSI 14" v={fmtNum(v.rsi, 1)} />
        <KV k="ATR 14" v={fmtNum(v.atr, digits)} />
        <KV k="MACD" v={fmtNum(v.macd, digits)} />
        <KV k="Signal / hist" v={`${fmtNum(v.macd_signal, digits)} / ${fmtNum(v.macd_histogram, digits)}`} />
        <KV k="BB upper" v={fmtNum(v.bb_upper, digits)} />
        <KV k="BB lower" v={fmtNum(v.bb_lower, digits)} />
        <p className="col-span-2 pt-1 text-[10.5px] text-dim">Volume-based values use the source&apos;s tick volume. Blank while an indicator warms up.</p>
      </PanelBody>
    </Panel>
  );
}

function PivotsPanel({ data, digits, tz }: { data: MtfAnalysis; digits: number; tz: string }) {
  const keys = ["r3", "r2", "r1", "p", "s1", "s2", "s3"];
  return (
    <Panel>
      <PanelHeader title="Pivot levels" meta="from the last completed D1 / W1 candle" />
      {data.pivots.length ? (
        <div className="overflow-x-auto">
          <Table>
            <thead>
              <Tr>
                <Th>Period</Th>
                <Th>Based on</Th>
                {keys.map((k) => (
                  <Th key={k} className="text-right">
                    {k.toUpperCase()}
                  </Th>
                ))}
              </Tr>
            </thead>
            <tbody>
              {data.pivots.map((p) => (
                <Tr key={p.period}>
                  <Td className="num font-semibold">{p.period}</Td>
                  <Td className="whitespace-nowrap text-[11px] text-muted">{fmtDateTime(p.based_on, tz)}</Td>
                  {keys.map((k) => (
                    <Td key={k} className={cn("num text-right", k === "p" && "text-accent")}>
                      {fmtNum(p.classic[k], digits)}
                    </Td>
                  ))}
                </Tr>
              ))}
            </tbody>
          </Table>
        </div>
      ) : (
        <PanelBody>
          <Empty>No completed D1 or W1 candle before the as-of time.</Empty>
        </PanelBody>
      )}
    </Panel>
  );
}

function SnapshotsPanel({ symbol, source, asOf, canCreate, tz }: { symbol: string; source: string; asOf: string; canCreate: boolean; tz: string }) {
  const qc = useQueryClient();
  const [results, setResults] = React.useState<Record<string, SnapshotVerification>>({});
  const list = useQuery({
    queryKey: ["analysis-snapshots", symbol],
    queryFn: () => api<SnapshotSummary[]>("/analysis/snapshots", { query: { symbol, limit: 10 } }),
  });
  const create = useMutation({
    mutationFn: () => api<SnapshotSummary>("/analysis/snapshots", { body: { symbol, source, as_of: asOf } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["analysis-snapshots", symbol] }),
  });
  const verify = useMutation({
    mutationFn: (id: string) => api<SnapshotVerification>(`/analysis/snapshots/${id}/verify`, { method: "POST" }),
    onSuccess: (v) => setResults((r) => ({ ...r, [v.snapshot_id]: v })),
  });
  return (
    <Panel>
      <PanelHeader
        title="Snapshots"
        meta="frozen results; verify re-runs the engine to prove nothing repainted"
        actions={
          canCreate ? (
            <Button size="sm" variant="default" onClick={() => create.mutate()} disabled={create.isPending}>
              <Camera className="size-3.5" /> Freeze this analysis
            </Button>
          ) : null
        }
      />
      {create.error ? (
        <div className="px-3 pt-2">
          <ErrorNote error={new Error(errorMessage(create.error))} />
        </div>
      ) : null}
      {list.data?.length ? (
        <div className="overflow-x-auto">
          <Table>
            <thead>
              <Tr>
                <Th>As of</Th>
                <Th>Source</Th>
                <Th>Result hash</Th>
                <Th>Created</Th>
                <Th />
              </Tr>
            </thead>
            <tbody>
              {list.data.map((s) => {
                const v = results[s.id];
                return (
                  <Tr key={s.id}>
                    <Td className="whitespace-nowrap">{fmtDateTime(s.as_of, tz)}</Td>
                    <Td>{s.source}</Td>
                    <Td className="num text-[11px] text-muted">{s.result_hash.slice(0, 12)}</Td>
                    <Td className="whitespace-nowrap text-[11px] text-muted">{fmtDateTime(s.created_at, tz)}</Td>
                    <Td className="text-right whitespace-nowrap">
                      {v ? (
                        <Badge tone={v.verdict === "reproduced" ? "up" : v.verdict === "repainted" ? "down" : "warn"} title={v.explanation}>
                          {v.verdict.replace("_", " ")}
                        </Badge>
                      ) : null}
                      <Button size="sm" variant="ghost" onClick={() => verify.mutate(s.id)} disabled={verify.isPending}>
                        <ShieldCheck className="size-3.5" /> Verify
                      </Button>
                    </Td>
                  </Tr>
                );
              })}
            </tbody>
          </Table>
        </div>
      ) : (
        <PanelBody>
          <Empty>{list.isLoading ? "Loading…" : "No snapshots for this instrument yet."}</Empty>
        </PanelBody>
      )}
    </Panel>
  );
}

function KV({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-muted">{k}</span>
      <span className="num text-right">{v}</span>
    </div>
  );
}
