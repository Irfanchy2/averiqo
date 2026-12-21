"use client";

import { Badge } from "@/components/ui/badge";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { fmtAge, fmtDateTime } from "@/lib/format";
import type { FeedHealth } from "@/lib/types";

const TONE: Record<FeedHealth["status"], "up" | "warn" | "down" | "neutral" | "info"> = {
  fresh: "up",
  stale: "down",
  market_closed: "neutral",
  no_data: "warn",
  historical_only: "info",
};

export function FeedHealthTable({ rows, tz, compact = false }: { rows: FeedHealth[] | undefined; tz: string; compact?: boolean }) {
  if (!rows) return <Empty>Loading…</Empty>;
  if (!rows.length) return <Empty>No instruments are active.</Empty>;
  return (
    <Table>
      <thead>
        <tr>
          <Th>Symbol</Th>
          <Th>Source</Th>
          {compact ? null : <Th>Kind</Th>}
          <Th>Last update</Th>
          <Th className="text-right">Age</Th>
          <Th>Status</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <Tr key={`${r.symbol}-${r.source}-${r.kind}`}>
            <Td className="font-medium">{r.symbol}</Td>
            <Td className="text-muted">{r.source}</Td>
            {compact ? null : <Td className="text-muted">{r.kind}</Td>}
            <Td className="num text-muted">{fmtDateTime(r.last_update, tz)}</Td>
            <Td className="num text-right text-muted">{fmtAge(r.age_seconds)}</Td>
            <Td>
              <Badge tone={TONE[r.status]}>{r.status.replace("_", " ")}</Badge>
            </Td>
          </Tr>
        ))}
      </tbody>
    </Table>
  );
}
