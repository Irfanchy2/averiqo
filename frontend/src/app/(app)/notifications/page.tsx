import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "Notifications" };

const config = {
  "title": "Notifications",
  "phase": 9,
  "summary": "Alerts for halts, risk breaches, fills, connectivity and data staleness.",
  "scope": [
    "Channels: email, Telegram, webhook",
    "Per-user routing and quiet hours",
    "Critical alerts (halt, broker disconnect, stale data) cannot be muted",
    "Delivery log in the audit trail"
  ],
  "blockers": [
    "Needs SMTP credentials and/or a Telegram bot token supplied by the operator."
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
