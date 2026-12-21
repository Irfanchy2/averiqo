import * as React from "react";

import { cn } from "@/lib/utils";

export function PageHeader({ title, description, actions }: { title: string; description?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end gap-3 border-b border-line px-5 py-3.5">
      <div className="min-w-0">
        <h1 className="text-[15px] font-semibold tracking-tight">{title}</h1>
        {description ? <p className="mt-0.5 text-[12px] text-muted">{description}</p> : null}
      </div>
      {actions ? <div className="ml-auto flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function PageBody({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("space-y-3 p-4 lg:p-5", className)} {...props} />;
}

/** Shown where a module is not built yet. States the plan and that nothing is simulated. */
export function NotIntegrated({ phase, what, children }: { phase: number; what: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-sm border border-dashed border-line-strong px-3 py-3">
      <div className="flex items-center gap-2">
        <span className="rounded-sm border border-line-strong px-1.5 text-[10px] font-medium tracking-wider text-muted uppercase">
          Phase {phase}
        </span>
        <span className="text-[12px] text-fg">{what}</span>
      </div>
      <p className="mt-1.5 text-[11.5px] leading-relaxed text-dim">
        {children ?? "Not integrated yet. No placeholder or simulated values are shown."}
      </p>
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return <p className="rounded-sm border border-down/40 bg-down-dim px-2.5 py-1.5 text-[12px] text-down">{message}</p>;
}
