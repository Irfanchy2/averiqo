"use client";

import * as React from "react";

// One shared 1 Hz clock for "age" displays and wall clocks. Exposed through
// useSyncExternalStore so render stays pure and every subscriber ticks together.

let current = Date.now();
const subscribers = new Set<() => void>();
let timer: number | undefined;

function subscribe(callback: () => void) {
  subscribers.add(callback);
  if (timer === undefined) {
    current = Date.now();
    timer = window.setInterval(() => {
      current = Date.now();
      subscribers.forEach((s) => s());
    }, 1000);
  }
  return () => {
    subscribers.delete(callback);
    if (!subscribers.size && timer !== undefined) {
      window.clearInterval(timer);
      timer = undefined;
    }
  };
}

/** Current epoch milliseconds, updated every second; null during server rendering. */
export function useNow(): number | null {
  return React.useSyncExternalStore(
    subscribe,
    () => current,
    () => null,
  );
}

export function ageSeconds(iso: string | null | undefined, now: number | null): number | null {
  if (!iso || now === null) return null;
  return Math.max(0, (now - Date.parse(iso)) / 1000);
}
