"use client";

import {
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  CrosshairMode,
  HistogramSeries,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  LineSeries,
  LineStyle,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import * as React from "react";

import { type Segment, type Zone, ZonesPrimitive } from "@/components/chart/zones-primitive";
import { fmtNum } from "@/lib/format";
import type { Candle } from "@/lib/types";

export interface OverlayLine {
  id: string;
  color: string;
  width?: 1 | 2;
  dashed?: boolean;
  points: { time: UTCTimestamp; value: number | null }[];
}

/** Everything drawn on top of the candles. Built from analysis results; never invented. */
export interface ChartOverlay {
  lines: OverlayLine[];
  markers: SeriesMarker<Time>[];
  zones: Zone[];
  segments: Segment[];
}

export const EMPTY_OVERLAY: ChartOverlay = { lines: [], markers: [], zones: [], segments: [] };

const COLORS = {
  bg: "#0f1216",
  grid: "#161b22",
  text: "#8b95a3",
  line: "#1e242d",
  up: "#2db37a",
  down: "#e5534b",
  developing: "#5e6876",
  volume: "rgba(90,159,214,0.35)",
  volumeDeveloping: "rgba(94,104,118,0.35)",
};

function formatter(tz: string, opts: Intl.DateTimeFormatOptions) {
  const f = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hourCycle: "h23", ...opts });
  return (t: Time) => f.format(new Date((t as number) * 1000));
}

/** Candles + tick-volume pane. Times are plotted as UTC instants and labelled in `tz`.
 * The still-forming (incomplete) candle is drawn in a neutral colour so it is never mistaken
 * for a closed bar. */
export function CandleChart({
  candles,
  digits,
  tz,
  intraday,
  overlay = EMPTY_OVERLAY,
}: {
  candles: Candle[];
  digits: number;
  tz: string;
  intraday: boolean;
  overlay?: ChartOverlay;
}) {
  const ref = React.useRef<HTMLDivElement>(null);
  const chartRef = React.useRef<IChartApi | null>(null);
  const seriesRef = React.useRef<{
    candles: ISeriesApi<"Candlestick">;
    volume: ISeriesApi<"Histogram">;
    markers: ISeriesMarkersPluginApi<Time>;
    zones: ZonesPrimitive;
    lines: Map<string, ISeriesApi<"Line">>;
  } | null>(null);

  React.useEffect(() => {
    if (!ref.current) return;
    const chart = createChart(ref.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: COLORS.bg },
        textColor: COLORS.text,
        fontFamily: "IBM Plex Mono, ui-monospace, monospace",
        fontSize: 11,
        panes: { separatorColor: COLORS.line, separatorHoverColor: COLORS.line },
        attributionLogo: true,
      },
      grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: COLORS.line },
      timeScale: { borderColor: COLORS.line, timeVisible: true, secondsVisible: false, rightOffset: 4 },
    });
    const candleSeries = chart.addSeries(
      CandlestickSeries,
      { upColor: COLORS.up, downColor: COLORS.down, borderVisible: false, wickUpColor: COLORS.up, wickDownColor: COLORS.down },
      0,
    );
    const volumeSeries = chart.addSeries(
      HistogramSeries,
      { priceFormat: { type: "volume" }, color: COLORS.volume, priceLineVisible: false, lastValueVisible: false },
      1,
    );
    chart.panes()[1]?.setStretchFactor(0.22);
    const zones = new ZonesPrimitive();
    candleSeries.attachPrimitive(zones);
    chartRef.current = chart;
    seriesRef.current = {
      candles: candleSeries,
      volume: volumeSeries,
      markers: createSeriesMarkers(candleSeries, []),
      zones,
      lines: new Map(),
    };
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, []);

  React.useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const full = formatter(tz, { day: "2-digit", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit" });
    const time = formatter(tz, { hour: "2-digit", minute: "2-digit" });
    const day = formatter(tz, { day: "2-digit", month: "short" });
    const month = formatter(tz, { month: "short", year: "2-digit" });
    const year = formatter(tz, { year: "numeric" });
    chart.applyOptions({
      localization: { timeFormatter: (t: Time) => full(t), priceFormatter: (p: number) => fmtNum(p, digits) },
      timeScale: {
        timeVisible: intraday,
        // TickMarkType: 0 Year, 1 Month, 2 DayOfMonth, 3 Time, 4 TimeWithSeconds
        tickMarkFormatter: (t: Time, type: number) => (type === 0 ? year(t) : type === 1 ? month(t) : type === 2 ? day(t) : time(t)),
      },
    });
    seriesRef.current?.candles.applyOptions({ priceFormat: { type: "price", precision: digits, minMove: 1 / 10 ** digits } });
  }, [tz, digits, intraday]);

  React.useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;
    series.candles.setData(
      candles.map((c) => {
        const t = (Date.parse(c.time) / 1000) as UTCTimestamp;
        const base = { time: t, open: c.open, high: c.high, low: c.low, close: c.close };
        return c.is_complete ? base : { ...base, color: COLORS.developing, wickColor: COLORS.developing, borderColor: COLORS.developing };
      }),
    );
    series.volume.setData(
      candles.map((c) => ({
        time: (Date.parse(c.time) / 1000) as UTCTimestamp,
        value: c.tick_volume,
        color: c.is_complete ? COLORS.volume : COLORS.volumeDeveloping,
      })),
    );
    chartRef.current?.timeScale().fitContent();
  }, [candles]);

  React.useEffect(() => {
    const chart = chartRef.current;
    const series = seriesRef.current;
    if (!chart || !series) return;
    const wanted = new Set(overlay.lines.map((l) => l.id));
    for (const [id, line] of series.lines) {
      if (!wanted.has(id)) {
        chart.removeSeries(line);
        series.lines.delete(id);
      }
    }
    for (const l of overlay.lines) {
      let line = series.lines.get(l.id);
      const opts = {
        color: l.color,
        lineWidth: l.width ?? 1,
        lineStyle: l.dashed ? LineStyle.Dashed : LineStyle.Solid,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      } as const;
      if (!line) {
        line = chart.addSeries(LineSeries, opts, 0);
        series.lines.set(l.id, line);
      } else {
        line.applyOptions(opts);
      }
      line.setData(l.points.map((p) => (p.value === null ? { time: p.time } : { time: p.time, value: p.value })));
    }
    series.markers.setMarkers([...overlay.markers].sort((a, b) => (a.time as number) - (b.time as number)));
    series.zones.set(overlay.zones, overlay.segments);
  }, [overlay]);

  return <div ref={ref} className="h-full min-h-[320px] w-full" />;
}
