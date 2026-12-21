"use client";

import Link from "next/link";
import * as React from "react";

import { Select } from "@/components/ui/input";
import { Empty } from "@/components/ui/table";
import { useBrokers } from "@/lib/queries";
import type { BrokerConnection } from "@/lib/types";

/** Read-only broker views need a connected bridge; this picks one (first connected by default). */
export function useBrokerPicker() {
  const brokers = useBrokers();
  const usable = (brokers.data ?? []).filter((b) => b.is_enabled && b.status !== "error");
  const [id, setId] = React.useState<string | null>(null);
  const current: BrokerConnection | undefined =
    usable.find((b) => b.id === id) ?? usable.find((b) => b.status === "connected") ?? usable[0];

  const picker = usable.length ? (
    <Select value={current?.id} onChange={(e) => setId(e.target.value)} className="w-[220px]" aria-label="Broker connection">
      {usable.map((b) => (
        <option key={b.id} value={b.id}>
          {b.name} · {b.environment} · {b.status}
        </option>
      ))}
    </Select>
  ) : null;

  const empty = brokers.isLoading ? (
    <Empty>Loading…</Empty>
  ) : (
    <Empty>
      No usable broker connection. Positions, orders and history come only from your broker via the MT5 bridge —{" "}
      <Link href="/brokers" className="text-accent hover:underline">
        add or fix a connection
      </Link>
      .
    </Empty>
  );
  return { current, picker, empty };
}
