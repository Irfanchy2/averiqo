"use client";

import { useQuery } from "@tanstack/react-query";

import { useBrokerPicker } from "@/components/broker-picker";
import { ErrorNote, NotIntegrated, PageBody, PageHeader } from "@/components/shell/page";
import { Badge } from "@/components/ui/badge";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/card";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useDisplayTz } from "@/lib/queries";
import type { PendingOrder } from "@/lib/types";

export default function OrdersPage() {
  const tz = useDisplayTz();
  const { current, picker, empty } = useBrokerPicker();
  const orders = useQuery({
    queryKey: ["orders", current?.id],
    queryFn: () => api<PendingOrder[]>(`/brokers/${current!.id}/orders`),
    enabled: !!current,
    refetchInterval: 10_000,
  });
  const rows = orders.data ?? [];
  return (
    <>
      <PageHeader title="Pending Orders" description="Working orders as reported by the broker terminal (read-only)." actions={picker} />
      <PageBody>
        {!current ? (
          empty
        ) : (
          <Panel>
            <PanelHeader title={current.name} meta={rows.length ? `${rows.length} pending` : undefined} />
            {orders.error ? (
              <PanelBody>
                <ErrorNote error={new Error(errorMessage(orders.error))} />
              </PanelBody>
            ) : rows.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Ticket</Th>
                    <Th>Symbol</Th>
                    <Th>Type</Th>
                    <Th className="text-right">Volume</Th>
                    <Th className="text-right">Price</Th>
                    <Th className="text-right">SL</Th>
                    <Th className="text-right">TP</Th>
                    <Th>Placed</Th>
                    <Th>Comment</Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((o) => (
                    <Tr key={o.ticket}>
                      <Td className="num text-dim">{o.ticket}</Td>
                      <Td className="font-medium">{o.symbol}</Td>
                      <Td>
                        <Badge tone={o.type.startsWith("buy") ? "up" : "down"}>{o.type.replaceAll("_", " ")}</Badge>
                      </Td>
                      <Td className="num text-right">{o.volume}</Td>
                      <Td className="num text-right">{o.price_open}</Td>
                      <Td className="num text-right">{o.sl ?? "—"}</Td>
                      <Td className="num text-right">{o.tp ?? "—"}</Td>
                      <Td className="num text-muted">{fmtDateTime(o.placed_at, tz)}</Td>
                      <Td className="max-w-[160px] truncate text-dim">{o.comment}</Td>
                    </Tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <Empty>{orders.isLoading ? "Loading…" : "No pending orders."}</Empty>
            )}
          </Panel>
        )}
        <NotIntegrated phase={8} what="Order placement, modification and cancellation">
          Paper orders arrive in Phase 7 and demo-broker orders through the MT5 bridge in Phase 8. Every order will need risk-engine
          approval first.
        </NotIntegrated>
      </PageBody>
    </>
  );
}
