import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "Risk Center" };

const config = {
  "title": "Risk Center",
  "phase": 5,
  "summary": "Deterministic risk engine: limits, exposure and kill switches.",
  "scope": [
    "Per-trade risk %, daily/weekly loss limits, max open positions and correlated exposure",
    "Position sizing from account equity, stop distance and broker contract specs",
    "Spread, slippage and margin checks before every order",
    "Automatic halt on limit breach; resume requires admin + MFA"
  ],
  "dependsOn": [
    "Broker account snapshots (available now)",
    "Broker symbol specs (available now)"
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
