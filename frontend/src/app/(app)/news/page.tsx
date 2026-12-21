import type { Metadata } from "next";

import { PlannedPage } from "@/components/shell/planned-page";

export const metadata: Metadata = { title: "News Intelligence" };

const config = {
  "title": "News Intelligence",
  "phase": 4,
  "summary": "Headline ingestion, de-duplication and sentiment as untrusted inputs.",
  "scope": [
    "Headline ingestion from licensed sources",
    "Entity and instrument tagging; sentiment with confidence",
    "Strict untrusted-content handling: text can never change permissions, risk settings or behaviour",
    "Source attribution on every item"
  ],
  "blockers": [
    "Requires licensed news feeds (e.g. a commercial news API). Scraping is out of scope."
  ]
};

export default function Page() {
  return <PlannedPage {...config} />;
}
