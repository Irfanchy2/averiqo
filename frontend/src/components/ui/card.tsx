import * as React from "react";

import { cn } from "@/lib/utils";

export function Panel({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <section className={cn("rounded-md border border-line bg-panel", className)} {...props} />;
}

export function PanelHeader({
  title,
  meta,
  actions,
  className,
}: {
  title: React.ReactNode;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("flex h-9 items-center gap-3 border-b border-line px-3", className)}>
      <h2 className="text-[12px] font-semibold tracking-wide text-fg">{title}</h2>
      {meta ? <span className="truncate text-[11px] text-dim">{meta}</span> : null}
      <div className="ml-auto flex items-center gap-1.5">{actions}</div>
    </header>
  );
}

export function PanelBody({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("p-3", className)} {...props} />;
}

export function Stat({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  tone?: "up" | "down" | "warn" | "muted";
}) {
  const toneClass =
    tone === "up" ? "text-up" : tone === "down" ? "text-down" : tone === "warn" ? "text-warn" : tone === "muted" ? "text-dim" : "text-fg";
  return (
    <div className="min-w-0">
      <div className="label">{label}</div>
      <div className={cn("num mt-1 truncate text-[17px] leading-6", toneClass)}>{value}</div>
      {sub ? <div className="mt-0.5 truncate text-[11px] text-dim">{sub}</div> : null}
    </div>
  );
}
