"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { BrokerConnection, FeedHealth, Instrument, SystemStatus } from "@/lib/types";

export function useSystemStatus() {
  return useQuery({ queryKey: ["system-status"], queryFn: () => api<SystemStatus>("/system/status"), refetchInterval: 15_000 });
}

export function useInstruments() {
  return useQuery({ queryKey: ["instruments"], queryFn: () => api<Instrument[]>("/instruments"), staleTime: 60_000 });
}

export function useBrokers() {
  return useQuery({ queryKey: ["brokers"], queryFn: () => api<BrokerConnection[]>("/brokers"), refetchInterval: 30_000 });
}

export function useFeedHealth() {
  return useQuery({ queryKey: ["feed-health"], queryFn: () => api<FeedHealth[]>("/market-data/health"), refetchInterval: 15_000 });
}

/** The current user's display time zone (Asia/Dubai, UTC, …). Everything is stored in UTC. */
export function useDisplayTz(): string {
  const { state } = useAuth();
  return state.status === "authenticated" ? state.user.display_timezone : "UTC";
}
