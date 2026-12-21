import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex h-[18px] items-center gap-1 rounded-sm border px-1.5 text-[10.5px] font-medium uppercase tracking-wider",
  {
    variants: {
      tone: {
        neutral: "border-line-strong text-muted",
        accent: "border-accent/50 bg-accent-dim text-accent",
        up: "border-up/40 bg-up-dim text-up",
        down: "border-down/50 bg-down-dim text-down",
        warn: "border-warn/40 bg-warn-dim text-warn",
        info: "border-info/40 bg-info-dim text-info",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export function Badge({
  className,
  tone,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}

export function Dot({ tone = "neutral" }: { tone?: "up" | "down" | "warn" | "neutral" | "info" }) {
  const color = {
    up: "bg-up",
    down: "bg-down",
    warn: "bg-warn",
    info: "bg-info",
    neutral: "bg-dim",
  }[tone];
  return <span className={cn("inline-block size-1.5 shrink-0 rounded-full", color)} aria-hidden />;
}
