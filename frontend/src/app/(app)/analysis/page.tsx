import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "AI Market Analysis" };

const config = {
  "title": "AI Market Analysis",
  "phase": 3,
  "summary": "Per-instrument analysis with bias, confidence, setup score and an explainable report.",
  "scope": [
    "Market bias and regime classification per instrument",
    "0–100 setup score with component breakdown (structure, liquidity, momentum, session, news risk)",
    "Structured AI trade reports: thesis, invalidation, risks, data used",
    "Evidence links to the exact candles and events used — no hidden inputs"
  ],
  "dependsOn": [
    "Phase 2 analysis engine (structure, indicators, regime): available on the Multi-Timeframe page",
    "Phase 4 news/calendar for the news-risk component"
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
