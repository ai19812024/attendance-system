"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Cloud, CloudOff, Info, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { CameraScanner } from "@/components/feature/attendance/camera-scanner";
import { LastScanCard } from "@/components/feature/attendance/last-scan-card";
import { CounterTile } from "@/components/feature/attendance/counter-tile";
import { useTenant, useTodayAttendance } from "@/lib/hooks";
import { useOfflineScan } from "@/lib/use-offline-scan";
import { lastScan as mockLastScan } from "@/lib/mock";

export default function AttendancePage() {
  const tenant = useTenant();
  const today  = useTodayAttendance();
  const scan   = useOfflineScan();
  const offline = !!tenant.error;

  const [input, setInput] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    inputRef.current?.focus();
    const onClick = () => inputRef.current?.focus();
    window.addEventListener("click", onClick);
    return () => window.removeEventListener("click", onClick);
  }, []);

  const rows = today.data?.rows ?? [];
  const present  = rows.filter((r) => r.Status === "Present").length;
  const absent   = rows.filter((r) => r.Status === "Absent").length;
  const late     = rows.filter((r) => r.Status === "Late").length;
  const unmarked = Math.max(0, 32 - rows.length);

  const submitScan = useCallback(
    async (id: string) => {
      const cleaned = id.trim();
      if (!cleaned) return;
      await scan.submit(cleaned);
    },
    [scan],
  );

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const id = input.trim();
    setInput("");
    await submitScan(id);
  }

  const showLast = scan.last ?? (offline ? mockLastScan : null);
  const inlineError = scan.error;

  return (
    <div>
      {offline && (
        <div className="mb-4 flex items-center gap-2 px-3 py-2 rounded-sm bg-warning-50 text-warning-500 text-meta font-medium">
          Showing demo data — backend at /api/v1 not reachable.
        </div>
      )}

      <div className="flex items-center gap-2 bg-info-50 text-info-500 text-meta font-medium px-3 py-2 rounded-sm mb-4">
        <Info className="h-3.5 w-3.5" />
        Scanning into
        <strong className="mx-0.5">
          AY {tenant.data?.academicYear || "—"}
        </strong>
        · <a className="underline cursor-pointer">Change</a>
      </div>

      <div className="flex items-end justify-between mb-6">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">
            Mark attendance
          </h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            {rows.length} marked today
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap justify-end">
          <SyncStatusChip
            online={scan.online}
            queueSize={scan.queueSize}
            draining={scan.draining}
            onSync={() => void scan.drain()}
          />
          <Button variant="secondary" disabled>
            <RotateCcw className="h-3.5 w-3.5" />
            Undo last (⌘Z)
          </Button>
          <Button variant="primary">Submit class attendance</Button>
        </div>
      </div>

      <div className="bg-surface border border-border rounded-lg p-7 grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-6">
        <div>
          <CameraScanner onDetected={submitScan} paused={scan.pending} />

          <form onSubmit={onSubmit} className="mt-5">
            <label className="text-[11px] font-medium uppercase tracking-[0.05em] text-text-3 mb-1.5 block">
              Scanner input (USB / fallback)
            </label>
            <input
              ref={inputRef}
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Scan or type StudentID then press Enter…"
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
              maxLength={64}
              className="
                w-full px-4 py-3
                bg-surface border border-border rounded-md
                text-h2 font-mono tabular tracking-[0.05em]
                focus:outline-none focus:border-brand-500
                disabled:opacity-50
              "
              disabled={scan.pending}
            />
            {inlineError && (
              <div className={`mt-2 text-meta ${scan.queueSize > 0 ? "text-warning-500" : "text-danger-500"}`}>
                {inlineError}
              </div>
            )}
          </form>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-5">
            <CounterTile label="Present"  value={present}  tone="present" />
            <CounterTile label="Absent"   value={absent}   tone="absent" />
            <CounterTile label="Late"     value={late}     tone="late" />
            <CounterTile label="Unmarked" value={unmarked} tone="unmarked" />
          </div>

          <div className="flex gap-2 mt-5">
            <Button variant="secondary">Mark all unmarked Absent</Button>
            <Button variant="ghost">Bulk actions ▾</Button>
          </div>

          {scan.recentDrains.length > 0 && (
            <RecentDrains drains={scan.recentDrains} />
          )}
        </div>

        {showLast && <LastScanCard scan={showLast} />}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Status chip — online + queue indicator with manual sync
// ---------------------------------------------------------------------------

interface SyncStatusChipProps {
  online: boolean;
  queueSize: number;
  draining: boolean;
  onSync: () => void;
}

function SyncStatusChip({
  online,
  queueSize,
  draining,
  onSync,
}: SyncStatusChipProps) {
  if (online && queueSize === 0 && !draining) {
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-success-50 text-success-500">
        <Cloud className="h-3.5 w-3.5" />
        Online
      </span>
    );
  }
  if (!online) {
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-warning-50 text-warning-500">
        <CloudOff className="h-3.5 w-3.5" />
        Offline
        {queueSize > 0 ? <> · {queueSize} queued</> : null}
      </span>
    );
  }
  // Online + items pending → offer manual sync.
  return (
    <button
      type="button"
      onClick={onSync}
      disabled={draining}
      className="
        inline-flex items-center gap-1.5
        px-2.5 py-1 rounded-full text-[11px] font-medium
        bg-info-50 text-info-500
        hover:bg-info-50/70
        transition-colors duration-fast ease-out
        disabled:opacity-60
      "
    >
      <Cloud className="h-3.5 w-3.5" />
      {draining ? "Syncing…" : `Sync ${queueSize} now`}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Recent drain results — fades after a few seconds via inline timestamp
// ---------------------------------------------------------------------------

function RecentDrains({
  drains,
}: {
  drains: import("@/lib/use-offline-scan").DrainOutcome[];
}) {
  return (
    <div className="mt-5">
      <div className="text-[11px] font-medium uppercase tracking-[0.05em] text-text-3 mb-2">
        Recent sync activity
      </div>
      <ul className="m-0 p-0 list-none space-y-1.5">
        {drains.map((d, i) => (
          <li
            key={i}
            className="
              flex items-center gap-2
              px-2.5 py-1.5 rounded-sm
              bg-surface-2 text-meta
            "
          >
            <span className="mono tabular text-text-2">
              {d.studentId}
            </span>
            {d.result ? (
              <span
                className={
                  d.result.status === "present"
                    ? "text-success-500"
                    : d.result.status === "duplicate"
                    ? "text-warning-500"
                    : "text-danger-500"
                }
              >
                {d.result.status === "present"
                  ? "Synced"
                  : d.result.status === "duplicate"
                  ? "Already marked today"
                  : d.result.status === "unknown"
                  ? "Unknown StudentID"
                  : "Error"}
              </span>
            ) : (
              <span className="text-danger-500">{d.error || "Failed"}</span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
