"use client";

import { LogOut, Menu } from "lucide-react";
import Link from "next/link";

import { Clocks } from "@/components/shell/clock";
import { EmergencyStop } from "@/components/shell/emergency-stop";
import { Badge, Dot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { hasRole, useAuth, useUser } from "@/lib/auth";
import { MODE_LABEL } from "@/lib/format";
import { useBrokers, useSystemStatus } from "@/lib/queries";
import { useStreamState } from "@/lib/stream";

export function Topbar({ onMenu }: { onMenu: () => void }) {
  const user = useUser();
  const { logout } = useAuth();
  const stream = useStreamState();
  const status = useSystemStatus();
  const brokers = useBrokers();

  // The stream pushes status every few seconds; fall back to the polled endpoint.
  const mode = stream.status?.operating_mode ?? status.data?.operating_mode;
  const halted = stream.status?.trading_halted ?? status.data?.trading_halted ?? false;
  const connected = (brokers.data ?? []).filter((b) => b.is_enabled && b.status === "connected").length;
  const brokerErrors = (brokers.data ?? []).filter((b) => b.is_enabled && b.status === "error").length;

  return (
    <header className="flex h-11 shrink-0 items-center gap-3 border-b border-line bg-panel px-3">
      <Button variant="ghost" size="sm" className="lg:hidden" onClick={onMenu} aria-label="Open navigation">
        <Menu />
      </Button>
      <div className="flex items-center gap-2">
        <span className="label">Mode</span>
        {mode ? (
          <Badge tone={mode === "live_autonomous" ? "down" : mode === "analysis" ? "info" : "accent"}>{MODE_LABEL[mode] ?? mode}</Badge>
        ) : (
          <Badge>…</Badge>
        )}
      </div>
      <div className="hidden items-center gap-3 text-[11px] text-muted sm:flex">
        <span className="flex items-center gap-1.5" title="Real-time stream to the backend">
          <Dot tone={stream.connected ? "up" : "down"} /> Stream {stream.connected ? "live" : "offline"}
        </span>
        <Link href="/brokers" className="flex items-center gap-1.5 hover:text-fg" title="Broker bridge connections">
          <Dot tone={brokerErrors ? "down" : connected ? "up" : "neutral"} />
          {brokers.data?.length ? `Brokers ${connected}/${brokers.data.length}` : "No broker"}
        </Link>
      </div>
      <div className="ml-auto flex items-center gap-3">
        <Clocks displayTz={user.display_timezone} />
        <EmergencyStop halted={halted} canHalt={hasRole(user, "trader")} />
        <div className="hidden items-center gap-2 border-l border-line pl-3 sm:flex">
          <div className="text-right leading-tight">
            <div className="max-w-[160px] truncate text-[12px]">{user.full_name || user.email}</div>
            <div className="text-[10px] tracking-wider text-dim uppercase">{user.role}</div>
          </div>
          <Button variant="ghost" size="sm" onClick={() => void logout()} aria-label="Sign out" title="Sign out">
            <LogOut />
          </Button>
        </div>
      </div>
    </header>
  );
}
