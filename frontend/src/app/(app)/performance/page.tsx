import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "Performance Analytics" };

const config = {
  "title": "Performance Analytics",
  "phase": 9,
  "summary": "Statistics computed from real broker deals and recorded decisions.",
  "scope": [
    "Win rate, expectancy, profit factor, max drawdown, Sharpe/Sortino",
    "Breakdowns by instrument, session, setup type and mode",
    "Equity curve from account snapshots",
    "Paper, demo and live results always reported separately"
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
