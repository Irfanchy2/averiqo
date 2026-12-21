"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as React from "react";

import { AuthProvider } from "@/lib/auth";
import { StepUpProvider } from "@/lib/stepup";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = React.useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { staleTime: 5_000, retry: 1, refetchOnWindowFocus: true } },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <AuthProvider>
        <StepUpProvider>{children}</StepUpProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
