"use client";

import { useQuery } from "@tanstack/react-query";

import { useBrokerPicker } from "@/components/broker-picker";
import { ErrorNote, NotIntegrated, PageBody, PageHeader } from "@/components/shell/page";
import { Badge } from "@/components/ui/badge";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/card";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { fmtDateTime, fmtNum, fmtSigned } from "@/lib/format";
import { useDisplayTz } from "@/lib/queries";
import type { Position } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function PositionsPage() {
  const tz = useDisplayTz();
  const { current, picker, empty } = useBrokerPicker();
  const positions = useQuery({
    queryKey: ["positions", current?.id],
    queryFn: () => api<Position[]>(`/brokers/${current!.id}/positions`),
    enabled: !!current,
    refetchInterval: 5_000,
  });
  const rows = positions.data ?? [];
  const total = rows.reduce((acc, p) => acc + p.profit + p.swap, 0);

  return (
    <>
      <PageHeader title="Active Positions" description="Open positions as reported by the broker terminal (read-only)." actions={picker} />
      <PageBody>
        {!current ? (
          empty
        ) : (
          <Panel>
            <PanelHeader
              title={current.name}
              meta={rows.length ? `${rows.length} open · floating ${fmtSigned(total)} ${current.account_currency ?? ""}` : undefined}
            />
            {positions.error ? (
              <PanelBody>
                <ErrorNote error={new Error(errorMessage(positions.error))} />
              </PanelBody>
            ) : rows.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Ticket</Th>
                    <Th>Symbol</Th>
                    <Th>Side</Th>
                    <Th className="text-right">Volume</Th>
                    <Th className="text-right">Open</Th>
                    <Th className="text-right">Current</Th>
                    <Th className="text-right">SL</Th>
                    <Th className="text-right">TP</Th>
                    <Th className="text-right">Profit</Th>
                    <Th className="text-right">Swap</Th>
                    <Th>Opened</Th>
                    <Th>Comment</Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((p) => (
                    <Tr key={p.ticket}>
                      <Td className="num text-dim">{p.ticket}</Td>
                      <Td className="font-medium">{p.symbol}</Td>
                      <Td>
                        <Badge tone={p.side === "buy" ? "up" : "down"}>{p.side}</Badge>
                      </Td>
                      <Td className="num text-right">{p.volume}</Td>
                      <Td className="num text-right">{p.price_open}</Td>
                      <Td className="num text-right">{p.price_current}</Td>
                      <Td className={cn("num text-right", p.sl ? "" : "text-warn")}>{p.sl ?? "none"}</Td>
                      <Td className="num text-right">{p.tp ?? "—"}</Td>
                      <Td className={cn("num text-right", p.profit > 0 ? "text-up" : p.profit < 0 ? "text-down" : "")}>{fmtSigned(p.profit)}</Td>
                      <Td className="num text-right text-muted">{fmtNum(p.swap)}</Td>
                      <Td className="num text-muted">{fmtDateTime(p.opened_at, tz)}</Td>
                      <Td className="max-w-[160px] truncate text-dim">{p.comment}</Td>
                    </Tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <Empty>{positions.isLoading ? "Loading…" : "No open positions."}</Empty>
            )}
          </Panel>
        )}
        <NotIntegrated phase={7} what="Trade management (break-even, partial close, trailing stop, time exit)">
          Management actions need the execution engine. A position without a stop-loss is highlighted; the platform will never widen or
          remove a stop to avoid a loss.
        </NotIntegrated>
      </PageBody>
    </>
  );
}
