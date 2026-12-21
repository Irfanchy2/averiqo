import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "Economic Calendar" };

const config = {
  "title": "Economic Calendar",
  "phase": 4,
  "summary": "Scheduled macro events with impact, forecast, previous and actual values.",
  "scope": [
    "High-impact event list in the display time zone",
    "Per-instrument currency/asset mapping",
    "News-protection windows: block new entries N minutes before/after high-impact events",
    "Post-event volatility measurement"
  ],
  "blockers": [
    "Requires a licensed economic-calendar data provider and API key. No free provider with redistribution rights is assumed."
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
