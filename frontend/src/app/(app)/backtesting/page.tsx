import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "Backtesting Lab" };

const config = {
  "title": "Backtesting Lab",
  "phase": 6,
  "summary": "Event-driven backtests with realistic costs on stored historical data.",
  "scope": [
    "Bar- and tick-level replay using point-in-time data (no look-ahead)",
    "Spread, commission, swap and slippage models",
    "Walk-forward and out-of-sample validation; parameter-stability checks",
    "Reports generated only from actual runs — never fabricated"
  ],
  "dependsOn": [
    "Historical data (Dukascopy import available now)",
    "Phase 3 strategies"
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
