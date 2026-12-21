"use client";

import { useNow } from "@/lib/clock";
import { fmtTime, tzOffsetLabel } from "@/lib/format";

export function Clocks({ displayTz }: { displayTz: string }) {
  const ms = useNow();
  const now = ms === null ? null : new Date(ms);
  return (
    <div className="hidden items-center gap-4 md:flex" suppressHydrationWarning>
      <div className="flex items-baseline gap-1.5">
        <span className="label">UTC</span>
        <span className="num text-[12px] text-fg">{now ? fmtTime(now, "UTC", true) : "--:--:--"}</span>
      </div>
      {displayTz !== "UTC" ? (
        <div className="flex items-baseline gap-1.5">
          <span className="label">{displayTz.split("/").pop()?.replace("_", " ")}</span>
          <span className="num text-[12px] text-fg">{now ? fmtTime(now, displayTz, true) : "--:--:--"}</span>
          <span className="num text-[10px] text-dim">{now ? tzOffsetLabel(displayTz, now) : ""}</span>
        </div>
      ) : null}
    </div>
  );
}
