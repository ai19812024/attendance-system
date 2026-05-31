"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError, api, type ScanResult } from "./api";
import { qk } from "./query-client";
import {
  countQueue,
  enqueueScan,
  incrementTries,
  listQueue,
  removeFromQueue,
} from "./offline-queue";

export interface DrainOutcome {
  studentId: string;
  result: ScanResult | null;
  error: string | null;
}

export interface OfflineScanState {
  /** Last successful or duplicate scan result (live UI). */
  last: ScanResult | null;
  /** Last user-facing error message from a real network failure. */
  error: string | null;
  /** True iff a scan POST is currently in flight. */
  pending: boolean;
  /** Browser thinks we're online. */
  online: boolean;
  /** Number of scans waiting in the local queue. */
  queueSize: number;
  /** True while we're draining the queue. */
  draining: boolean;
  /** Last few drain outcomes (newest first), capped at 10. */
  recentDrains: DrainOutcome[];
}

/**
 * Composite hook for the attendance scanner.
 *
 *   * Online → calls /api/v1/attendance/scan directly.
 *   * Offline OR fetch failed → enqueues locally in IndexedDB.
 *   * Drains the queue on `online` event + once on mount.
 *   * Keeps the v2.4 cache invalidation pattern: a successful
 *     "present" scan invalidates today + dashboard.
 *
 * The Flask backend's dedup rule means draining a stale offline scan
 * for someone already marked today returns "duplicate" — we surface
 * that as an outcome rather than treating it as a failure.
 */
export function useOfflineScan() {
  const qc = useQueryClient();
  const [state, setState] = useState<OfflineScanState>({
    last: null,
    error: null,
    pending: false,
    online: typeof navigator !== "undefined" ? navigator.onLine : true,
    queueSize: 0,
    draining: false,
    recentDrains: [],
  });
  const drainingRef = useRef(false);

  // Refresh queueSize when items change.
  const refreshQueueSize = useCallback(async () => {
    try {
      const n = await countQueue();
      setState((s) => ({ ...s, queueSize: n }));
    } catch {
      /* IDB unavailable — best-effort */
    }
  }, []);

  // --- Drain logic --------------------------------------------------------

  const drain = useCallback(async (): Promise<DrainOutcome[]> => {
    if (drainingRef.current) return [];
    drainingRef.current = true;
    setState((s) => ({ ...s, draining: true }));

    const outcomes: DrainOutcome[] = [];
    let touchedToday = false;

    try {
      const items = await listQueue();
      for (const item of items) {
        // Stop early if we've gone offline mid-drain.
        if (typeof navigator !== "undefined" && !navigator.onLine) break;

        try {
          await incrementTries(item.id);
          const result = await api.attendance.scan(item.studentId);
          await removeFromQueue(item.id);
          outcomes.push({
            studentId: item.studentId,
            result,
            error: null,
          });
          if (result.status === "present" || result.status === "duplicate") {
            touchedToday = true;
          }
        } catch (err) {
          // 4xx → permanent; drop from queue so we don't retry forever.
          // 5xx / network → leave in place + stop draining for now.
          if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
            await removeFromQueue(item.id);
            outcomes.push({
              studentId: item.studentId,
              result: null,
              error: err.message,
            });
          } else {
            outcomes.push({
              studentId: item.studentId,
              result: null,
              error: err instanceof Error ? err.message : "Network error",
            });
            // Bail — preserve queue order for the next attempt.
            break;
          }
        }
      }

      if (touchedToday) {
        await Promise.all([
          qc.invalidateQueries({ queryKey: qk.todayAttendance() }),
          qc.invalidateQueries({ queryKey: qk.dashboard() }),
        ]);
      }
    } finally {
      drainingRef.current = false;
      setState((s) => ({
        ...s,
        draining: false,
        recentDrains: [
          ...outcomes.slice(-10).reverse(),
          ...s.recentDrains,
        ].slice(0, 10),
      }));
      await refreshQueueSize();
    }

    return outcomes;
  }, [qc, refreshQueueSize]);

  // --- Submit a single scan ----------------------------------------------

  const submit = useCallback(
    async (studentId: string): Promise<ScanResult | null> => {
      const cleaned = studentId.trim();
      if (!cleaned) return null;

      const isOnline =
        typeof navigator === "undefined" || navigator.onLine;

      // If we already have a backlog, append rather than racing — keeps
      // the order users expect.
      if (isOnline && state.queueSize === 0) {
        setState((s) => ({ ...s, pending: true, error: null }));
        try {
          const result = await api.attendance.scan(cleaned);
          // Cache invalidation handled by useScan elsewhere, but the
          // scanner page binds this hook directly — invalidate here.
          if (result.status === "present") {
            await Promise.all([
              qc.invalidateQueries({ queryKey: qk.todayAttendance() }),
              qc.invalidateQueries({ queryKey: qk.dashboard() }),
            ]);
          }
          setState((s) => ({ ...s, last: result, pending: false }));
          return result;
        } catch (err) {
          // Permanent errors stop here. Transient ones → queue + drain
          // when we come back.
          const isPermanent =
            err instanceof ApiError && err.status >= 400 && err.status < 500;
          if (isPermanent) {
            setState((s) => ({
              ...s,
              pending: false,
              error: err instanceof Error ? err.message : "Scan failed",
            }));
            return null;
          }
          await enqueueScan(cleaned);
          setState((s) => ({
            ...s,
            pending: false,
            error: "Saved offline — will sync when reconnected.",
          }));
          await refreshQueueSize();
          return null;
        }
      }

      // Offline path — straight to queue.
      await enqueueScan(cleaned);
      setState((s) => ({
        ...s,
        last: null,
        error: isOnline
          ? "Queued behind earlier offline scans."
          : "You're offline — scan saved locally.",
      }));
      await refreshQueueSize();
      return null;
    },
    [qc, refreshQueueSize, state.queueSize],
  );

  // --- Wire to navigator online events ------------------------------------

  useEffect(() => {
    if (typeof window === "undefined") return;

    const onOnline = () => {
      setState((s) => ({ ...s, online: true }));
      void drain();
    };
    const onOffline = () => {
      setState((s) => ({ ...s, online: false }));
    };

    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);

    // Boot: if anything is queued, try to drain immediately.
    void refreshQueueSize();
    if (navigator.onLine) void drain();

    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, [drain, refreshQueueSize]);

  return { ...state, submit, drain, refreshQueueSize };
}
