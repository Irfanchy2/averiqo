"use client";

import { PageBody, PageHeader } from "@/components/shell/page";
import { Badge } from "@/components/ui/badge";
import { Panel } from "@/components/ui/card";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { fmtDecimal } from "@/lib/format";
import { useInstruments } from "@/lib/queries";

export default function InstrumentsPage() {
  const instruments = useInstruments();
  return (
    <>
      <PageHeader
        title="Instruments"
        description="Platform instrument registry. Broker symbols (e.g. XAUUSDm on Exness) are mapped to these through aliases when symbols are synced."
      />
      <PageBody>
        <Panel>
          {instruments.data?.length ? (
            <Table>
              <thead>
                <tr>
                  <Th>Symbol</Th>
                  <Th>Class</Th>
                  <Th className="text-right">Digits</Th>
                  <Th className="text-right">Contract</Th>
                  <Th>Hours</Th>
                  <Th>Day boundary</Th>
                  <Th>Correlation</Th>
                  <Th>Dukascopy</Th>
                  <Th>Broker aliases</Th>
                  <Th>State</Th>
                </tr>
              </thead>
              <tbody>
                {instruments.data.map((i) => {
                  const duka = i.data_source_symbols.dukascopy;
                  return (
                    <Tr key={i.symbol}>
                      <Td>
                        <div className="font-medium">{i.symbol}</div>
                        <div className="text-[10.5px] text-dim">{i.display_name}</div>
                      </Td>
                      <Td className="text-muted">{i.asset_class}</Td>
                      <Td className="num text-right">{i.digits}</Td>
                      <Td className="num text-right">{fmtDecimal(i.contract_size)}</Td>
                      <Td className="text-muted">{i.market_hours}</Td>
                      <Td className="text-muted">{i.day_boundary}</Td>
                      <Td className="text-muted">{i.correlation_group}</Td>
                      <Td className="text-muted">
                        {duka ? (
                          <>
                            {duka.symbol} <span className="text-dim">÷{duka.point_divisor}</span>{" "}
                            {duka.divisor_verified ? <Badge tone="up">verified</Badge> : <Badge tone="warn">unverified</Badge>}
                          </>
                        ) : (
                          "—"
                        )}
                      </Td>
                      <Td className="max-w-[260px] truncate text-[11px] text-dim" title={i.broker_symbol_aliases.join(", ")}>
                        {i.broker_symbol_aliases.join(", ")}
                      </Td>
                      <Td>
                        <Badge tone={i.is_active ? (i.market_open_now ? "up" : "neutral") : "warn"}>
                          {i.is_active ? (i.market_open_now ? "open" : "closed") : "inactive"}
                        </Badge>
                      </Td>
                    </Tr>
                  );
                })}
              </tbody>
            </Table>
          ) : (
            <Empty>{instruments.isLoading ? "Loading…" : "No instruments. Run `averiqo seed`."}</Empty>
          )}
        </Panel>
        <p className="text-[11px] leading-relaxed text-dim">
          &ldquo;Unverified&rdquo; means the Dukascopy price scale has not yet been checked against real data for that symbol; imports are
          rejected if prices fall outside the instrument&apos;s sanity range, so a wrong scale fails loudly instead of storing bad data.
        </p>
      </PageBody>
    </>
  );
}
