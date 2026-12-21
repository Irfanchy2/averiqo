"use client";

import * as React from "react";

import { Sidebar } from "@/components/shell/sidebar";
import { Topbar } from "@/components/shell/topbar";
import { useRequireAuth } from "@/lib/auth";
import { StreamProvider } from "@/lib/stream";
import { cn } from "@/lib/utils";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const state = useRequireAuth();
  const [navOpen, setNavOpen] = React.useState(false);

  if (state.status !== "authenticated") {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <span className="label">{state.status === "loading" ? "Restoring session…" : "Redirecting to sign in…"}</span>
      </div>
    );
  }

  return (
    <StreamProvider>
      <div className="flex h-screen overflow-hidden">
        <div
          className={cn(
            "fixed inset-y-0 left-0 z-40 w-[220px] -translate-x-full transition-transform lg:static lg:translate-x-0",
            navOpen && "translate-x-0",
          )}
        >
          <Sidebar onNavigate={() => setNavOpen(false)} />
        </div>
        {navOpen ? <div className="fixed inset-0 z-30 bg-black/50 lg:hidden" onClick={() => setNavOpen(false)} /> : null}
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar onMenu={() => setNavOpen(true)} />
          <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
        </div>
      </div>
    </StreamProvider>
  );
}
