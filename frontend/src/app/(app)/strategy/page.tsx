import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "Strategy Builder" };

const config = {
  "title": "Strategy Builder",
  "phase": 3,
  "summary": "Versioned, parameterised strategy definitions with validation.",
  "scope": [
    "Rule-based strategy definitions with explicit parameters",
    "Versioning: every change creates a new version; live strategies are frozen",
    "Validation against forbidden behaviours (martingale, grid, averaging down, stop widening)",
    "Promotion path: backtest → paper → demo → live, each gated"
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
