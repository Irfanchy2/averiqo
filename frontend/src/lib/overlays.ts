import type { SeriesMarker, Time, UTCTimestamp } from "lightweight-charts";

import type { ChartOverlay, OverlayLine } from "@/components/chart/candle-chart";
import type { Segment, Zone } from "@/components/chart/zones-primitive";
import type { PivotLevels, TimeframeDetailResponse } from "@/lib/analysis";

export const OVERLAYS = [
  { key: "ema", label: "EMA 20/50/200" },
  { key: "bollinger", label: "Bollinger" },
  { key: "vwap", label: "VWAP" },
  { key: "structure", label: "BOS / CHoCH" },
  { key: "order_blocks", label: "Order blocks" },
  { key: "fvg", label: "FVG" },
  { key: "liquidity", label: "Liquidity" },
  { key: "msnr", label: "MSNR levels" },
  { key: "pivots", label: "Pivots (D1)" },
] as const;

export type OverlayKey = (typeof OVERLAYS)[number]["key"];

export const DEFAULT_OVERLAYS: OverlayKey[] = ["ema", "structure", "order_blocks", "fvg"];

const C = {
  emaFast: "#e3b341",
  emaSlow: "#5a9fd6",
  emaTrend: "#b083f0",
  bands: "#6e7681",
  vwap: "#39c5cf",
  up: "#2db37a",
  down: "#e5534b",
  liquidity: "#8b95a3",
  equal: "#e3b341",
  pivot: "#6e7681",
};

const ts = (iso: string) => (Date.parse(iso) / 1000) as UTCTimestamp;

function line(id: string, color: string, times: UTCTimestamp[], values: (number | null)[], extra: Partial<OverlayLine> = {}): OverlayLine {
  return { id, color, points: times.map((time, i) => ({ time, value: values[i] ?? null })), ...extra };
}

/** Builds chart overlays from one timeframe's analysis. Only closed-candle results are drawn; the
 * engine's own definitions decide what is active (unfilled gaps, order blocks not invalidated,
 * untraded liquidity, MSNR levels not broken). */
export function buildOverlay(
  data: TimeframeDetailResponse | undefined,
  enabled: ReadonlySet<OverlayKey>,
  pivots: PivotLevels | undefined,
): ChartOverlay {
  if (!data) return { lines: [], markers: [], zones: [], segments: [] };
  const { candles, events, series, analysis } = data.detail;
  const times = candles.map((c) => ts(c.time));
  const lines: OverlayLine[] = [];
  const markers: SeriesMarker<Time>[] = [];
  const zones: Zone[] = [];
  const segments: Segment[] = [];

  if (enabled.has("ema")) {
    lines.push(line("ema_fast", C.emaFast, times, series.ema_fast));
    lines.push(line("ema_slow", C.emaSlow, times, series.ema_slow));
    lines.push(line("ema_trend", C.emaTrend, times, series.ema_trend, { width: 2 }));
  }
  if (enabled.has("bollinger")) {
    lines.push(line("bb_upper", C.bands, times, series.bb_upper, { dashed: true }));
    lines.push(line("bb_basis", C.bands, times, series.bb_basis));
    lines.push(line("bb_lower", C.bands, times, series.bb_lower, { dashed: true }));
  }
  if (enabled.has("vwap") && analysis.vwap_anchor) {
    lines.push(line("vwap", C.vwap, times, series.vwap, { width: 2 }));
  }
  if (enabled.has("structure")) {
    for (const b of events.breaks.slice(-10)) {
      segments.push({
        start: ts(b.swing_time),
        end: ts(b.time),
        price: b.level,
        color: b.direction === "bullish" ? C.up : C.down,
        dashed: b.kind === "BOS",
        label: b.kind,
      });
    }
  }
  if (enabled.has("order_blocks")) {
    for (const ob of events.order_blocks.filter((o) => o.invalidated_index === null).slice(-6)) {
      const up = ob.direction === "bullish";
      zones.push({
        start: ts(ob.time),
        end: null,
        top: ob.top,
        bottom: ob.bottom,
        fill: up ? "rgba(45,179,122,0.10)" : "rgba(229,83,75,0.10)",
        border: up ? "rgba(45,179,122,0.6)" : "rgba(229,83,75,0.6)",
        label: ob.mitigated_index === null ? `${up ? "Bull" : "Bear"} OB` : `${up ? "Bull" : "Bear"} OB · mitigated`,
      });
    }
  }
  if (enabled.has("fvg")) {
    for (const g of events.fair_value_gaps.filter((x) => x.filled_index === null).slice(-8)) {
      const up = g.direction === "bullish";
      zones.push({
        start: ts(g.start_time),
        end: null,
        top: g.top,
        bottom: g.bottom,
        fill: up ? "rgba(90,159,214,0.10)" : "rgba(229,152,75,0.10)",
        border: up ? "rgba(90,159,214,0.55)" : "rgba(229,152,75,0.55)",
        label: "FVG",
      });
    }
  }
  if (enabled.has("liquidity")) {
    for (const sw of [...analysis.active.liquidity_above, ...analysis.active.liquidity_below]) {
      segments.push({
        start: ts(sw.time),
        end: null,
        price: sw.price,
        color: C.liquidity,
        dashed: true,
        label: sw.kind === "high" ? "BSL" : "SSL",
      });
    }
    for (const eq of analysis.active.equal_levels) {
      segments.push({
        start: ts(eq.first_time),
        end: null,
        price: eq.level,
        color: C.equal,
        dashed: true,
        label: eq.kind === "equal_highs" ? "EQH" : "EQL",
      });
    }
    for (const sw of events.swings.filter((s) => s.sweep === "sweep").slice(-6)) {
      const at = sw.swept_index !== null ? candles[sw.swept_index] : undefined;
      if (!at) continue;
      markers.push(
        sw.kind === "high"
          ? { time: ts(at.time), position: "aboveBar", shape: "arrowDown", color: C.down, text: "sweep" }
          : { time: ts(at.time), position: "belowBar", shape: "arrowUp", color: C.up, text: "sweep" },
      );
    }
  }
  if (enabled.has("msnr")) {
    for (const lv of analysis.active.msnr_levels) {
      segments.push({
        start: ts(lv.time),
        end: null,
        price: lv.price,
        color: lv.kind === "A" ? "rgba(229,83,75,0.8)" : "rgba(45,179,122,0.8)",
        dashed: lv.touched_at !== null,
        label: `${lv.kind}${lv.touched_at === null ? " fresh" : ""}`,
      });
    }
  }
  if (enabled.has("pivots") && pivots && times.length) {
    const from = Date.parse(pivots.based_on) / 1000 + 86_400;
    const start = times.find((t) => t >= from);
    if (start !== undefined) {
      for (const [name, price] of Object.entries(pivots.classic)) {
        segments.push({ start, end: null, price, color: C.pivot, dashed: name !== "p", label: name.toUpperCase() });
      }
    }
  }
  return { lines, markers, zones, segments };
}
