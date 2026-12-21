// Mirrors of backend response models (backend/src/averiqo/**/router.py).

export type Role = "admin" | "trader" | "viewer";
export type OperatingMode = "analysis" | "paper" | "demo_autonomous" | "live_autonomous";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  display_timezone: string;
  mfa_enabled: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface SystemStatus {
  server_time: string;
  version: string;
  environment: string;
  operating_mode: OperatingMode;
  mode_changed_at: string | null;
  trading_halted: boolean;
  halt_reason: string | null;
  halted_at: string | null;
  live_trading_allowed_by_env: boolean;
  components: Record<string, boolean>;
  mode_gates: { mode: OperatingMode; allowed: boolean; reasons: string[] }[];
}

export interface Instrument {
  id: number;
  symbol: string;
  display_name: string;
  asset_class: string;
  base_currency: string;
  quote_currency: string;
  digits: number;
  tick_size: string;
  contract_size: string;
  min_volume: string;
  max_volume: string;
  volume_step: string;
  market_hours: string;
  day_boundary: string;
  correlation_group: string;
  priority: number;
  is_active: boolean;
  data_source_symbols: Record<string, { symbol: string; point_divisor: number; divisor_verified?: boolean }>;
  broker_symbol_aliases: string[];
  notes: string | null;
  market_open_now: boolean;
}

export interface Candle {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume: number;
  spread: number | null;
  is_complete: boolean;
}

export interface CandlesResponse {
  symbol: string;
  source: string;
  timeframe: string;
  day_boundary: string;
  as_of: string | null;
  volume_note: string;
  candles: Candle[];
}

export interface Quote {
  symbol: string;
  broker_symbol: string | null;
  source: string;
  bid: number;
  ask: number;
  spread: number;
  ts: string;
  received_at: string;
}

export interface FeedHealth {
  symbol: string;
  source: string;
  kind: "historical" | "live" | "none";
  last_update: string | null;
  age_seconds: number | null;
  market_open: boolean;
  status: "fresh" | "stale" | "market_closed" | "no_data" | "historical_only";
}

export interface IngestJob {
  id: string;
  source: string;
  kind: string;
  instrument_id: number;
  range_start: string;
  range_end: string;
  status: string;
  progress: Record<string, unknown>;
  rows_written: number;
  error: string | null;
  attempts: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface BrokerConnection {
  id: string;
  name: string;
  adapter: string;
  environment: "demo" | "live";
  broker_name: string;
  bridge_url: string;
  day_boundary: string;
  is_enabled: boolean;
  status: "unknown" | "connected" | "disconnected" | "error" | "degraded";
  status_detail: string | null;
  last_heartbeat_at: string | null;
  last_latency_ms: number | null;
  account_login: string | null;
  account_server: string | null;
  account_currency: string | null;
  account_trade_mode: string | null;
  created_at: string;
}

export interface AccountOverview {
  connection_id: string;
  latest: {
    ts: string;
    currency: string;
    balance: number;
    equity: number;
    margin: number;
    free_margin: number;
    margin_level: number | null;
    floating_profit: number;
  } | null;
  windows: { label: string; start: string; start_equity: number | null; change: number | null; change_pct: number | null }[];
  drawdown: { peak_equity: number; current_pct: number | null; measured_since: string; note: string } | null;
  stale?: boolean;
}

export interface Position {
  ticket: number;
  symbol: string;
  side: "buy" | "sell";
  volume: number;
  price_open: number;
  sl: number | null;
  tp: number | null;
  price_current: number;
  profit: number;
  swap: number;
  magic: number | null;
  comment: string | null;
  opened_at: string;
}

export interface PendingOrder {
  ticket: number;
  symbol: string;
  type: string;
  volume: number;
  price_open: number;
  sl: number | null;
  tp: number | null;
  comment: string | null;
  placed_at: string;
}

export interface Deal {
  ticket: number;
  symbol: string;
  type: string;
  entry: string | null;
  volume: number;
  price: number;
  profit: number;
  commission: number;
  swap: number;
  fee: number;
  comment: string | null;
  time: string;
}

export interface AuditEntry {
  id: number;
  occurred_at: string;
  actor_type: string;
  actor_label: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  outcome: "success" | "denied" | "failure";
  ip: string | null;
  details: Record<string, unknown>;
  hash: string;
}

export interface SessionsNow {
  now: string;
  display_timezone: string;
  active_sessions: string[];
  active_kill_zones: string[];
  windows: { name: string; kind: string; start: string; end: string; active: boolean }[];
  market_open: Record<string, boolean>;
}
