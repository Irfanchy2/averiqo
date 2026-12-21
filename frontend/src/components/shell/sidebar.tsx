"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { NAV } from "@/components/shell/nav";
import { cn } from "@/lib/utils";

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav className="flex h-full flex-col overflow-y-auto border-r border-line bg-panel" aria-label="Main">
      <div className="flex h-11 shrink-0 items-center border-b border-line px-4">
        <span className="text-[13px] font-semibold tracking-[0.24em]">AVERIQO</span>
      </div>
      <div className="flex-1 py-2">
        {NAV.map((section) => (
          <div key={section.group} className="mb-2">
            <div className="label px-4 pt-2 pb-1">{section.group}</div>
            {section.items.map((item) => {
              const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={onNavigate}
                  className={cn(
                    "mx-2 flex h-7 items-center gap-2.5 rounded-sm px-2 text-[12.5px] transition-colors",
                    active ? "bg-hover text-fg" : "text-muted hover:bg-hover/70 hover:text-fg",
                  )}
                >
                  <Icon className={cn("size-3.5 shrink-0", active ? "text-accent" : "text-dim")} />
                  <span className="truncate">{item.label}</span>
                  {item.phase ? <span className="num ml-auto text-[10px] text-dim">P{item.phase}</span> : null}
                </Link>
              );
            })}
          </div>
        ))}
      </div>
      <div className="border-t border-line px-4 py-3 text-[10.5px] leading-relaxed text-dim">
        P<i>n</i> = arrives in roadmap phase <i>n</i>. Unbuilt pages show no simulated data.
      </div>
    </nav>
  );
}
