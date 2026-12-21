"use client";

import { useQuery } from "@tanstack/react-query";
import * as React from "react";

import { useBrokerPicker } from "@/components/broker-picker";
import { ErrorNote, PageBody, PageHeader } from "@/components/shell/page";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { fmtDateTime, fmtNum, fmtSigned } from "@/lib/format";
import { useDisplayTz } from "@/lib/queries";
import type { Deal } from "@/lib/types";
import { cn } from "@/lib/utils";

const RANGES = { "1": "Last 24 hours", "7": "Last 7 days", "30": "Last 30 days", "90": "Last 90 days" } as const;

export default function HistoryPage() {
  const tz = useDisplayTz();
  const { current, picker, empty } = useBrokerPicker();
  const [days, setDays] = React.useState<keyof typeof RANGES>("7");
  const deals = useQuery({
    queryKey: ["deals", current?.id, days],
    queryFn: () => api<Deal[]>(`/brokers/${current!.id}/deals`, { query: { days } }),
    enabled: !!current,
  });
  const rows = deals.data ?? [];
  const net = rows.reduce((a, d) => a + d.profit + d.commission + d.swap + d.fee, 0);

  return (
    <>
      <PageHeader
        title="Trading History"
        description="Deals from the broker's history (read-only). Statistics are computed only from these real deals."
        actions={
          <>
            <Select value={days} onChange={(e) => setDays(e.target.value as keyof typeof RANGES)} className="w-[150px]" aria-label="Range">
              {Object.entries(RANGES).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
            {picker}
          </>
        }
      />
      <PageBody>
        {!current ? (
          empty
        ) : (
          <Panel>
            <PanelHeader
              title={current.name}
              meta={rows.length ? `${rows.length} deals · net ${fmtSigned(net)} ${current.account_currency ?? ""} (profit + commission + swap + fees)` : undefined}
            />
            {deals.error ? (
              <PanelBody>
                <ErrorNote error={new Error(errorMessage(deals.error))} />
              </PanelBody>
            ) : rows.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Time</Th>
                    <Th>Ticket</Th>
                    <Th>Symbol</Th>
                    <Th>Type</Th>
                    <Th>Entry</Th>
                    <Th className="text-right">Volume</Th>
                    <Th className="text-right">Price</Th>
                    <Th className="text-right">Profit</Th>
                    <Th className="text-right">Comm.</Th>
                    <Th className="text-right">Swap</Th>
                    <Th>Comment</Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((d) => (
                    <Tr key={d.ticket}>
                      <Td className="num text-muted">{fmtDateTime(d.time, tz, true)}</Td>
                      <Td className="num text-dim">{d.ticket}</Td>
                      <Td className="font-medium">{d.symbol || "—"}</Td>
                      <Td className="text-muted">{d.type}</Td>
                      <Td className="text-muted">{d.entry ?? "—"}</Td>
                      <Td className="num text-right">{d.volume}</Td>
                      <Td className="num text-right">{d.price}</Td>
                      <Td className={cn("num text-right", d.profit > 0 ? "text-up" : d.profit < 0 ? "text-down" : "")}>{fmtSigned(d.profit)}</Td>
                      <Td className="num text-right text-muted">{fmtNum(d.commission)}</Td>
                      <Td className="num text-right text-muted">{fmtNum(d.swap)}</Td>
                      <Td className="max-w-[160px] truncate text-dim">{d.comment}</Td>
                    </Tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <Empty>{deals.isLoading ? "Loading…" : "No deals in this range."}</Empty>
            )}
          </Panel>
        )}
      </PageBody>
    </>
  );
}
