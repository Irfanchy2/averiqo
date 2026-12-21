import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "Multi-Timeframe Analysis" };

const config = {
  "title": "Multi-Timeframe Analysis",
  "phase": 2,
  "summary": "Top-down D1 → M1 alignment computed from closed candles only.",
  "scope": [
    "Per-timeframe trend, structure (BOS/CHoCH), key levels and premium/discount",
    "Alignment matrix across W1, D1, H4, H1, M15, M5, M1",
    "Point-in-time evaluation (as_of) so research results cannot use future data",
    "Indicator panel: EMA, RSI, ATR, VWAP, Bollinger, ADX on stored candles"
  ],
  "dependsOn": [
    "Stored candles (available now)",
    "Phase 2 analysis engine"
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
