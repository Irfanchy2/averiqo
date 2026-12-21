"use client";

import * as React from "react";

import { getAccessToken, onTokenChange } from "@/lib/api";
import type { OperatingMode, Quote } from "@/lib/types";

export interface StreamState {
  connected: boolean;
  status: { operating_mode: OperatingMode; trading_halted: boolean; halt_reason: string | null; server_time: string } | null;
  quotes: Quote[];
  lastMessageAt: number | null;
}

function streamUrl() {
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  if (configured) return configured;
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/stream`;
}

/** Authenticated WebSocket with exponential reconnect. The token is sent as the first message,
 * never in the URL. */
export function useStream(): StreamState {
  const [state, setState] = React.useState<StreamState>({ connected: false, status: null, quotes: [], lastMessageAt: null });
  const [token, setToken] = React.useState<string | null>(getAccessToken());

  React.useEffect(() => onTokenChange(setToken), []);

  React.useEffect(() => {
    if (!token) return;
    let ws: WebSocket | null = null;
    let attempts = 0;
    let closed = false;
    let timer: number | undefined;

    const connect = () => {
      ws = new WebSocket(streamUrl());
      ws.onopen = () => ws?.send(JSON.stringify({ type: "auth", token }));
      ws.onmessage = (event) => {
        attempts = 0;
        const msg = JSON.parse(event.data);
        setState((prev) => {
          const next = { ...prev, connected: true, lastMessageAt: Date.now() };
          if (msg.type === "status") next.status = msg;
          if (msg.type === "quotes") next.quotes = msg.quotes;
          return next;
        });
      };
      ws.onclose = () => {
        setState((prev) => ({ ...prev, connected: false }));
        if (closed) return;
        attempts += 1;
        timer = window.setTimeout(connect, Math.min(30_000, 1000 * 2 ** attempts));
      };
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(timer);
      ws?.close();
    };
  }, [token]);

  return state;
}

const StreamContext = React.createContext<StreamState | null>(null);

export function StreamProvider({ children }: { children: React.ReactNode }) {
  const value = useStream();
  return <StreamContext.Provider value={value}>{children}</StreamContext.Provider>;
}

export function useStreamState() {
  const ctx = React.useContext(StreamContext);
  if (!ctx) throw new Error("useStreamState outside StreamProvider");
  return ctx;
}
