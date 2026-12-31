import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "Trade Opportunities" };

const config = {
  "title": "Trade Opportunities",
  "phase": 3,
  "summary": "Candidate setups that passed analysis, with the full reasoning and risk plan.",
  "scope": [
    "Setups with entry, stop, targets and R:R ≥ 1:2",
    "Score, confluences and explicit invalidation",
    "Why-not list for rejected setups",
    "Requires risk-engine approval before any order in paper/demo/live modes"
  ],
  "dependsOn": [
    "Phase 2 analysis (available)",
    "Phase 3 decision engine",
    "Phase 5 risk engine"
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
