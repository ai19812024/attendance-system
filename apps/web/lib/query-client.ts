"use client";

import { QueryClient } from "@tanstack/react-query";
import { ApiError } from "./api";

/**
 * Singleton QueryClient. Module-level so HMR doesn't cycle the cache
 * on every save, and so any component that imports it gets the same
 * instance.
 *
 * Defaults are tuned for a school-admin workload:
 *   * staleTime 30 s — most data doesn't need second-fresh.
 *   * refetchOnWindowFocus true — admins flip tabs a lot.
 *   * retry: don't retry on 4xx (auth / validation are deterministic).
 */
export function buildQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        gcTime: 5 * 60_000,
        refetchOnWindowFocus: true,
        retry: (failureCount, error) => {
          if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
            return false;
          }
          return failureCount < 2;
        },
      },
      mutations: {
        retry: false,
      },
    },
  });
}

/**
 * Query-key namespaces. Centralised so invalidation lines up exactly
 * with the queries that read them — typo'd keys → silent staleness.
 */
export const qk = {
  auth:       () => ["auth", "me"]                       as const,
  tenant:     () => ["tenant"]                           as const,
  dashboard:  () => ["dashboard"]                        as const,
  todayAttendance: () => ["attendance", "today"]         as const,
  students:   () => ["students", "list"]                 as const,
  student:    (id: string) => ["students", "detail", id] as const,
  absences:   (filters?: { status?: string }) =>
    ["absences", "list", filters?.status ?? "all"]      as const,
  absence:    (id: string) => ["absences", "detail", id] as const,
  years:      () => ["years"]                            as const,
  reportAttendance: (filters: Record<string, string>) =>
    ["reports", "attendance", filters] as const,
  reportBirthdays:  (month: number)    =>
    ["reports", "birthdays", month] as const,
  users:      () => ["users", "list"]                    as const,
  parentMe:      () => ["parent", "me"]                  as const,
  parentHistory: () => ["parent", "history"]             as const,
  // v3.5 — calendar.
  calendar:      () => ["calendar", "snapshot"]          as const,
  calendarToday: () => ["calendar", "today"]             as const,
  // v3.7 — ID-card templates (status only — image bytes never enter
  // the query cache; <img> tags load them directly).
  idcardTemplates: () => ["idcards", "templates"]        as const,
};
