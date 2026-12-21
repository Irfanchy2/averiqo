import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "AI Decision Journal" };

const config = {
  "title": "AI Decision Journal",
  "phase": 3,
  "summary": "Every decision (including WAIT and NO TRADE) with its inputs and reasoning.",
  "scope": [
    "Immutable record of decisions and the data snapshot used",
    "Outcome tracking linked to broker deals",
    "Filtering by instrument, decision type and score",
    "Feeds the controlled-learning review in Phase 8"
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
