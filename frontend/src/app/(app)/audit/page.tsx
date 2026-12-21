"use client";

import { useInfiniteQuery, useMutation } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import * as React from "react";

import { ErrorNote, PageBody, PageHeader } from "@/components/shell/page";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Panel, PanelBody } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Empty, Table, Td, Th, Tr } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { hasRole, useUser } from "@/lib/auth";
import { fmtDateTime } from "@/lib/format";
import { useDisplayTz } from "@/lib/queries";
import type { AuditEntry } from "@/lib/types";

interface Verify {
  ok: boolean;
  checked: number;
  first_invalid_id: number | null;
  reason: string | null;
}

export default function AuditPage() {
  const user = useUser();
  const tz = useDisplayTz();
  const [action, setAction] = React.useState("");
  const [outcome, setOutcome] = React.useState("");
  const [expanded, setExpanded] = React.useState<number | null>(null);

  const pages = useInfiniteQuery({
    queryKey: ["audit", action, outcome],
    queryFn: ({ pageParam }) =>
      api<{ items: AuditEntry[]; next_before_id: number | null }>("/audit", {
        query: { action: action || undefined, outcome: outcome || undefined, before_id: pageParam ?? undefined, limit: 100 },
      }),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_before_id,
    enabled: hasRole(user, "trader"),
  });
  const verify = useMutation({ mutationFn: () => api<Verify>("/audit/verify") });
  const rows = pages.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <>
      <PageHeader
        title="Audit Logs"
        description="Append-only and hash-chained: the database rejects updates and deletes, and any edit breaks the chain."
        actions={
          hasRole(user, "admin") ? (
            <Button onClick={() => verify.mutate()} disabled={verify.isPending}>
              <ShieldCheck /> Verify chain
            </Button>
          ) : null
        }
      />
      <PageBody>
        {verify.data ? (
          <p
            className={`rounded-sm border px-2.5 py-1.5 text-[12px] ${verify.data.ok ? "border-up/40 bg-up-dim text-up" : "border-down/40 bg-down-dim text-down"}`}
          >
            {verify.data.ok
              ? `Chain intact — ${verify.data.checked.toLocaleString()} entries verified.`
              : `Chain broken at entry #${verify.data.first_invalid_id}: ${verify.data.reason}`}
          </p>
        ) : null}
        {verify.error ? <ErrorNote error={new Error(errorMessage(verify.error))} /> : null}
        {!hasRole(user, "trader") ? (
          <Empty>The audit log requires the trader role.</Empty>
        ) : (
          <Panel>
            <PanelBody className="flex flex-wrap gap-2 border-b border-line">
              <Input placeholder="Action prefix, e.g. auth. or system.mode" value={action} onChange={(e) => setAction(e.target.value)} className="max-w-[280px]" />
              <Select value={outcome} onChange={(e) => setOutcome(e.target.value)} className="max-w-[140px]">
                <option value="">any outcome</option>
                <option value="success">success</option>
                <option value="denied">denied</option>
                <option value="failure">failure</option>
              </Select>
            </PanelBody>
            {rows.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th className="w-[70px]">#</Th>
                    <Th>Time</Th>
                    <Th>Actor</Th>
                    <Th>Action</Th>
                    <Th>Entity</Th>
                    <Th>Outcome</Th>
                    <Th>IP</Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((a) => (
                    <React.Fragment key={a.id}>
                      <Tr className="cursor-pointer" onClick={() => setExpanded(expanded === a.id ? null : a.id)}>
                        <Td className="num text-dim">{a.id}</Td>
                        <Td className="num text-muted">{fmtDateTime(a.occurred_at, tz, true)}</Td>
                        <Td className="max-w-[200px] truncate">{a.actor_label ?? a.actor_type}</Td>
                        <Td className="font-mono text-[11.5px]">{a.action}</Td>
                        <Td className="max-w-[200px] truncate text-muted">{a.entity_type ? `${a.entity_type}:${a.entity_id ?? ""}` : "—"}</Td>
                        <Td>
                          <Badge tone={a.outcome === "success" ? "up" : a.outcome === "denied" ? "warn" : "down"}>{a.outcome}</Badge>
                        </Td>
                        <Td className="num text-dim">{a.ip ?? "—"}</Td>
                      </Tr>
                      {expanded === a.id ? (
                        <tr className="bg-panel-2">
                          <td colSpan={7} className="px-3 py-2">
                            <pre className="overflow-x-auto font-mono text-[11px] whitespace-pre-wrap text-muted">{JSON.stringify(a.details, null, 2)}</pre>
                            <div className="mt-1 font-mono text-[10px] text-dim">sha256 {a.hash}</div>
                          </td>
                        </tr>
                      ) : null}
                    </React.Fragment>
                  ))}
                </tbody>
              </Table>
            ) : (
              <Empty>{pages.isLoading ? "Loading…" : "No matching entries."}</Empty>
            )}
            {pages.hasNextPage ? (
              <PanelBody className="border-t border-line text-center">
                <Button size="sm" onClick={() => void pages.fetchNextPage()} disabled={pages.isFetchingNextPage}>
                  Load older
                </Button>
              </PanelBody>
            ) : null}
          </Panel>
        )}
      </PageBody>
    </>
  );
}
