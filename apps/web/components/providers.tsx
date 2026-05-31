"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { buildQueryClient } from "@/lib/query-client";

/**
 * Top-level client providers:
 *   * TanStack Query cache.
 *   * Service worker registration (v2.5 PWA shell). The SW is
 *     intentionally a no-op for `/api/*` so authenticated data
 *     stays fresh per request.
 */
export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(buildQueryClient);

  useEffect(() => {
    if (process.env.NODE_ENV !== "production") return;
    if (typeof navigator === "undefined") return;
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js").catch(() => {
      /* registration failures are non-fatal */
    });
  }, []);

  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
