import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";

/* Types mirror backend/src/averiqo/modules/analysis (engine, structure, regime, mtf, service). */

export type Bias = "bullish" | "bearish" | "neutral";
export type Trend = "bullish" | "bearish" | "undefined";
export type RegimeLabel =
  | "insufficient_data"
  | "illiquid"
  | "high_volatility"
  | "trending_up"
  | "trending_down"
  | "ranging"
  | "transitional";

export interface Swing {
  kind: "high" | "low";
  index: number;
  time: string;
  price: number;
  confirmed_index: number;
  confirmed_at: string;
  swept_index: number | null;
  swept_at: string | null;
  sweep: "sweep" | "run" | null;
}

export interface StructureBreak {
  kind: "BOS" | "CHoCH";
  direction: "bullish" | "bearish";
  level: number;
  swing_index: number;
  swing_time: string;
  index: number;
  time: string;
  confirmed_at: string;
}

export interface OrderBlock {
  direction: "bullish" | "bearish";
  index: number;
  time: string;
  top: number;
  bottom: number;
  break_index: number;
  confirmed_at: string;
  mitigated_index: number | null;
  mitigated_at: string | null;
  invalidated_index: number | null;
  invalidated_at: string | null;
}

export interface FairValueGap {
  direction: "bullish" | "bearish";
  index: number;
  start_time: string;
  top: number;
  bottom: number;
  ce: number;
  confirmed_at: string;
  touched_index: number | null;
  touched_at: string | null;
  filled_index: number | null;
  filled_at: string | null;
}

export interface EqualLevel {
  kind: "equal_highs" | "equal_lows";
  first_time: string;
  first_price: number;
  second_time: string;
  second_price: number;
  level: number;
  tolerance: number;
  confirmed_at: string;
  swept_at: string | null;
}

export interface MsnrLevel {
  kind: "A" | "V";
  index: number;
  time: string;
  price: number;
  confirmed_at: string;
  touched_at: string | null;
  broken_at: string | null;
}

export interface DealingRange {
  high: number;
  low: number;
  equilibrium: number;
  position: number;
  zone: "premium" | "discount" | "equilibrium";
}

export interface StructureState {
  trend: Trend;
  last_break: StructureBreak | null;
  last_swing_high: Swing | null;
  last_swing_low: Swing | null;
  dealing_range: DealingRange | null;
}

export interface ActiveLevels {
  liquidity_above: Swing[];
  liquidity_below: Swing[];
  equal_levels: EqualLevel[];
  order_blocks: OrderBlock[];
  fair_value_gaps: FairValueGap[];
  msnr_levels: MsnrLevel[];
}

export interface Regime {
  label: RegimeLabel;
  flags: RegimeLabel[];
  reasons: string[];
  metrics: Record<string, number | null>;
}

export interface BiasReading {
  structure: Bias;
  ema: Bias;
  bias: Bias;
  strength: "strong" | "weak" | "none";
  score: number;
}

export interface IndicatorValues {
  ema_fast: number | null;
  ema_slow: number | null;
  ema_trend: number | null;
  rsi: number | null;
  atr: number | null;
  adx: number | null;
  plus_di: number | null;
  minus_di: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_histogram: number | null;
  bb_upper: number | null;
  bb_basis: number | null;
  bb_lower: number | null;
  vwap: number | null;
}

export interface TimeframeAnalysis {
  timeframe: string;
  bars: number;
  first_open: string | null;
  last_open: string | null;
  known_at: string | null;
  close: number | null;
  vwap_anchor: string | null;
  indicators: IndicatorValues;
  structure: StructureState;
  active: ActiveLevels;
  regime: Regime;
  bias: BiasReading;
}

export interface TimeframeStatus {
  timeframe: string;
  status: "ok" | "insufficient_data" | "no_data";
  stale: boolean;
  analysis: TimeframeAnalysis;
}

export interface Alignment {
  score: number | null;
  direction: Bias;
  aligned: boolean;
  used: string[];
  missing: string[];
  agreeing: string[];
  conflicting: string[];
  neutral: string[];
}

export interface PivotLevels {
  period: "D1" | "W1";
  based_on: string;
  high: number;
  low: number;
  close: number;
  classic: Record<string, number>;
  fibonacci: Record<string, number>;
  camarilla: Record<string, number>;
}

export interface MtfAnalysis {
  symbol: string;
  source: string;
  as_of: string;
  engine_version: string;
  params_hash: string;
  input_fingerprint: string;
  market_open: boolean;
  timeframes: TimeframeStatus[];
  alignment: Alignment;
  pivots: PivotLevels[];
  warnings: string[];
}

export interface IndicatorSeries {
  ema_fast: (number | null)[];
  ema_slow: (number | null)[];
  ema_trend: (number | null)[];
  bb_upper: (number | null)[];
  bb_basis: (number | null)[];
  bb_lower: (number | null)[];
  vwap: (number | null)[];
  rsi: (number | null)[];
  atr: (number | null)[];
  adx: (number | null)[];
  macd: (number | null)[];
  macd_signal: (number | null)[];
  macd_histogram: (number | null)[];
}

export interface TimeframeDetailResponse {
  symbol: string;
  source: string;
  as_of: string;
  engine_version: string;
  params_hash: string;
  input_fingerprint: string;
  detail: {
    analysis: TimeframeAnalysis;
    candles: { time: string; open: number; high: number; low: number; close: number; volume: number }[];
    events: {
      swings: Swing[];
      breaks: StructureBreak[];
      order_blocks: OrderBlock[];
      fair_value_gaps: FairValueGap[];
      equal_levels: EqualLevel[];
      msnr_levels: MsnrLevel[];
    };
    series: IndicatorSeries;
  };
}

export interface SnapshotSummary {
  id: string;
  instrument_id: number;
  source: string;
  kind: string;
  as_of: string;
  engine_version: string;
  params_hash: string;
  input_fingerprint: string;
  result_hash: string;
  note: string | null;
  created_by: string | null;
  created_at: string;
}

export interface SnapshotVerification {
  snapshot_id: string;
  match: boolean;
  verdict: "reproduced" | "input_changed" | "engine_changed" | "repainted";
  explanation: string;
  stored_result_hash: string;
  recomputed_result_hash: string;
  stored_engine_version: string;
  current_engine_version: string;
}

export const MTF_TIMEFRAMES = ["W1", "D1", "H4", "H1", "M15", "M5", "M1"] as const;

export function useMtf(symbol: string, source: string, asOf: string | null, enabled = true) {
  return useQuery({
    queryKey: ["analysis-mtf", symbol, source, asOf],
    queryFn: () => api<MtfAnalysis>("/analysis/mtf", { query: { symbol, source, as_of: asOf ?? undefined } }),
    refetchInterval: asOf ? false : 60_000,
    enabled,
  });
}

export function useTimeframeDetail(symbol: string, source: string, timeframe: string, enabled: boolean, asOf: string | null = null) {
  return useQuery({
    queryKey: ["analysis-tf", symbol, source, timeframe, asOf],
    queryFn: () =>
      api<TimeframeDetailResponse>("/analysis/timeframe", { query: { symbol, source, timeframe, as_of: asOf ?? undefined } }),
    enabled,
    refetchInterval: asOf ? false : 60_000,
  });
}

export const REGIME_LABEL: Record<RegimeLabel, string> = {
  insufficient_data: "Insufficient data",
  illiquid: "Illiquid",
  high_volatility: "High volatility",
  trending_up: "Trending up",
  trending_down: "Trending down",
  ranging: "Ranging",
  transitional: "Transitional",
};

export function regimeTone(label: RegimeLabel): "up" | "down" | "warn" | "neutral" | "info" {
  if (label === "trending_up") return "up";
  if (label === "trending_down") return "down";
  if (label === "high_volatility" || label === "illiquid") return "warn";
  if (label === "ranging") return "info";
  return "neutral";
}

export function biasTone(b: Bias | Trend): "up" | "down" | "neutral" {
  return b === "bullish" ? "up" : b === "bearish" ? "down" : "neutral";
}
