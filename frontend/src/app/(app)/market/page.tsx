"use client";

import { useQuery } from "@tanstack/react-query";
import * as React from "react";

import { CandleChart } from "@/components/chart/candle-chart";
import { ErrorNote, NotIntegrated } from "@/components/shell/page";
import { Badge, Dot } from "@/components/ui/badge";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Empty } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { ageSeconds, useNow } from "@/lib/clock";
import { fmtAge, fmtDateTime, fmtDecimal, fmtNum } from "@/lib/format";
import { useDisplayTz, useInstruments } from "@/lib/queries";
import { useStreamState } from "@/lib/stream";
import type { CandlesResponse, Instrument, Quote } from "@/lib/types";
import { cn } from "@/lib/utils";

const TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1"] as const;
type Tf = (typeof TIMEFRAMES)[number];

interface SeriesSummary {
  source: string;
  timeframe: string;
  count: number;
  first: string | null;
  last: string | null;
}

function quoteFor(quotes: Quote[], symbol: string) {
  return quotes.find((q) => q.symbol === symbol);
}

export default function MarketPage() {
  const tz = useDisplayTz();
  const now = useNow();
  const instruments = useInstruments();
  const stream = useStreamState();
  const [symbol, setSymbol] = React.useState("XAUUSD");
  const [tf, setTf] = React.useState<Tf>("H1");
  const [source, setSource] = React.useState<string | null>(null);

  const instrument = instruments.data?.find((i) => i.symbol === symbol);

  const sources = useQuery({
    queryKey: ["sources", symbol],
    queryFn: () => api<{ symbol: string; series: SeriesSummary[] }>("/market-data/sources", { query: { symbol } }),
  });
  const available = React.useMemo(() => [...new Set((sources.data?.series ?? []).map((s) => s.source))], [sources.data]);
  const activeSource = source && available.includes(source) ? source : (available[0] ?? "dukascopy");

  const candles = useQuery({
    queryKey: ["candles", symbol, tf, activeSource],
    queryFn: () => api<CandlesResponse>("/market-data/candles", { query: { symbol, timeframe: tf, source: activeSource, limit: 1500 } }),
    enabled: available.length > 0,
    refetchInterval: 30_000,
  });

  const rows = candles.data?.candles ?? [];
  const last = rows.at(-1);
  const prevClose = rows.at(-2)?.close;
  const live = quoteFor(stream.quotes, symbol);
  const seriesInfo = sources.data?.series.find((s) => s.source === activeSource && s.timeframe === tf);

  return (
    <div className="flex h-full min-h-0 flex-col lg:flex-row">
      <aside className="w-full shrink-0 border-b border-line bg-panel lg:w-[260px] lg:border-r lg:border-b-0">
        <div className="flex h-9 items-center justify-between border-b border-line px-3">
          <span className="text-[12px] font-semibold">Watchlist</span>
          <span className="flex items-center gap-1.5 text-[10.5px] text-dim">
            <Dot tone={stream.quotes.length ? "up" : "neutral"} />
            {stream.quotes.length ? "live quotes" : "no live feed"}
          </span>
        </div>
        <ul className="max-h-[260px] overflow-y-auto lg:max-h-none">
          {(instruments.data ?? []).map((inst) => (
            <WatchRow
              key={inst.symbol}
              inst={inst}
              quote={quoteFor(stream.quotes, inst.symbol)}
              now={now}
              active={inst.symbol === symbol}
              onSelect={() => setSymbol(inst.symbol)}
            />
          ))}
        </ul>
      </aside>

      <section className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-2.5">
          <div>
            <div className="flex items-baseline gap-2">
              <h1 className="text-[16px] font-semibold">{symbol}</h1>
              <span className="text-[11.5px] text-muted">{instrument?.display_name}</span>
            </div>
            <div className="mt-0.5 flex items-center gap-2 text-[11px] text-dim">
              {instrument ? (
                <Badge tone={instrument.market_open_now ? "up" : "neutral"}>{instrument.market_open_now ? "market open" : "market closed"}</Badge>
              ) : null}
              {live ? (
                <span className="num">
                  {live.source} · bid {fmtNum(live.bid, instrument?.digits ?? 2)} · ask {fmtNum(live.ask, instrument?.digits ?? 2)}
                </span>
              ) : last ? (
                <span>
                  Historical close <span className="num text-muted">{fmtNum(last.close, instrument?.digits ?? 2)}</span> at{" "}
                  {fmtDateTime(last.time, tz)} · not a live price
                </span>
              ) : null}
            </div>
          </div>
          {last && prevClose ? (
            <div className={cn("num text-[13px]", last.close >= prevClose ? "text-up" : "text-down")}>
              {fmtNum(last.close - prevClose, instrument?.digits ?? 2)} ({fmtNum(((last.close - prevClose) / prevClose) * 100)}%)
              <span className="ml-1 text-[10.5px] text-dim">vs prior bar</span>
            </div>
          ) : null}
          <div className="ml-auto flex items-center gap-2">
            <div className="flex rounded-sm border border-line" role="tablist" aria-label="Timeframe">
              {TIMEFRAMES.map((t) => (
                <button
                  key={t}
                  role="tab"
                  aria-selected={t === tf}
                  onClick={() => setTf(t)}
                  className={cn("num h-7 px-2 text-[11.5px] transition-colors", t === tf ? "bg-hover text-accent" : "text-muted hover:text-fg")}
                >
                  {t}
                </button>
              ))}
            </div>
            <Select value={activeSource} onChange={(e) => setSource(e.target.value)} aria-label="Data source" className="w-[150px]">
              {available.length ? available.map((s) => <option key={s}>{s}</option>) : <option>dukascopy</option>}
            </Select>
          </div>
        </div>

        <div className="relative min-h-[360px] flex-1">
          {candles.error ? (
            <div className="p-4">
              <ErrorNote error={new Error(errorMessage(candles.error))} />
            </div>
          ) : !available.length && !sources.isLoading ? (
            <div className="p-6">
              <Empty>
                No stored candles for {symbol}. Import history under <b>Market Data</b> (Dukascopy) or connect an MT5 bridge.
              </Empty>
            </div>
          ) : rows.length ? (
            <CandleChart candles={rows} digits={instrument?.digits ?? 2} tz={tz} intraday={!["D1", "W1"].includes(tf)} />
          ) : (
            <div className="p-6">
              <Empty>{candles.isLoading ? "Loading candles…" : `No ${tf} candles from ${activeSource}.`}</Empty>
            </div>
          )}
        </div>

        <div className="grid gap-3 border-t border-line p-3 md:grid-cols-3">
          <Panel>
            <PanelHeader title="Series" meta={`${activeSource} · ${tf}`} />
            <PanelBody className="space-y-1 text-[12px]">
              <Row k="Bars stored" v={seriesInfo ? seriesInfo.count.toLocaleString() : "—"} />
              <Row k="First" v={fmtDateTime(seriesInfo?.first, tz)} />
              <Row k="Last" v={fmtDateTime(seriesInfo?.last, tz)} />
              <Row k="Last bar age" v={fmtAge(ageSeconds(last?.time, now))} />
              <Row k="Day boundary" v={candles.data?.day_boundary ?? instrument?.day_boundary ?? "—"} />
              <p className="pt-1 text-[10.5px] leading-snug text-dim">
                {candles.data?.volume_note}. Grey candle = still forming. Times shown in {tz}.
              </p>
            </PanelBody>
          </Panel>
          <Panel>
            <PanelHeader title="Contract" meta="Platform reference spec" />
            <PanelBody className="space-y-1 text-[12px]">
              <Row k="Asset class" v={instrument?.asset_class ?? "—"} />
              <Row k="Digits / tick" v={instrument ? `${instrument.digits} / ${fmtDecimal(instrument.tick_size)}` : "—"} />
              <Row k="Contract size" v={fmtDecimal(instrument?.contract_size)} />
              <Row k="Market hours" v={instrument?.market_hours ?? "—"} />
              <p className="pt-1 text-[10.5px] leading-snug text-dim">Broker specs override these once symbols are synced from MT5.</p>
            </PanelBody>
          </Panel>
          <Panel>
            <PanelHeader title="Analysis" />
            <PanelBody>
              <NotIntegrated phase={2} what="Structure, liquidity, indicators and regime overlays">
                Market-structure detection (BOS/CHoCH, order blocks, FVGs, liquidity) and indicators arrive in Phase 2, built on
                closed candles only. Nothing is drawn until it exists.
              </NotIntegrated>
            </PanelBody>
          </Panel>
        </div>
      </section>
    </div>
  );
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-muted">{k}</span>
      <span className="num truncate text-right">{v}</span>
    </div>
  );
}

function WatchRow({
  inst,
  quote,
  now,
  active,
  onSelect,
}: {
  inst: Instrument;
  quote: Quote | undefined;
  now: number | null;
  active: boolean;
  onSelect: () => void;
}) {
  const age = ageSeconds(quote?.received_at, now);
  return (
    <li>
      <button
        onClick={onSelect}
        className={cn(
          "flex w-full items-center gap-2 border-b border-line/60 px-3 py-1.5 text-left transition-colors",
          active ? "bg-hover" : "hover:bg-hover/60",
        )}
      >
        <Dot tone={quote ? (age !== null && age < 15 ? "up" : "warn") : "neutral"} />
        <div className="min-w-0 flex-1">
          <div className={cn("text-[12.5px] font-medium", active && "text-accent")}>{inst.symbol}</div>
          <div className="truncate text-[10.5px] text-dim">{inst.display_name}</div>
        </div>
        <div className="text-right">
          {quote ? (
            <>
              <div className="num text-[12px]">{fmtNum(quote.bid, inst.digits)}</div>
              <div className="num text-[10px] text-dim">spr {fmtNum(quote.spread, inst.digits)}</div>
            </>
          ) : (
            <div className="text-[10.5px] text-dim">{inst.market_open_now ? "no feed" : "closed"}</div>
          )}
        </div>
      </button>
    </li>
  );
}
