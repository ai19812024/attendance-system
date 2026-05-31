"use client";

/**
 * /calendar — v3.5 school-calendar admin page.
 *
 * Two layers compose into the working-day decision, mirroring the
 * backend `calendar_mod.is_working_day` rule:
 *
 *   • Weekly pattern    — picked once per year ("Mon–Fri" etc.)
 *   • Calendar overrides — individual dates marked as "holiday"
 *                          (off) or "working" (on, even if weekend).
 *
 * UX goals
 *   1. Operator can see a full month at a glance and tell which days
 *      are working without reading any text.
 *   2. One click on a day opens a modal to toggle its state.
 *   3. The weekly pattern is editable inline at the top so changes
 *      to the baseline don't require diving into a separate page.
 *   4. The picker, day grid and entry list all live in a single
 *      React Query subscription — when one mutation lands, the
 *      whole page reflects it instantly.
 */

import {
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from "react";
import {
  ChevronLeft,
  ChevronRight,
  CalendarRange,
  CheckCircle2,
  AlertCircle,
  Plus,
  Trash2,
  Sparkles,
} from "lucide-react";
import {
  Card,
  CardBody,
  CardHeader,
  CardSub,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  useCalendar,
  useAddHoliday,
  useAddOverride,
  useRemoveCalendarEntry,
  useSetWorkingDays,
} from "@/lib/hooks";

// ─── Tiny utilities (kept inline — they're page-local) ─────────────────

const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

function pad2(n: number) {
  return n < 10 ? "0" + n : String(n);
}

/** ISO date for a given y/m (1-based month)/d. */
function isoOf(y: number, m: number, d: number): string {
  return `${y}-${pad2(m)}-${pad2(d)}`;
}

/** Day-of-week label (Mon-first) for a given ISO date string. */
function weekdayOf(iso: string): "Mon" | "Tue" | "Wed" | "Thu" | "Fri" | "Sat" | "Sun" {
  // Use parts split to avoid TZ surprises.
  const [y, m, d] = iso.split("-").map((n) => parseInt(n, 10));
  // JS getDay: 0=Sun..6=Sat. Convert to Mon=0.
  const dow = (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
  return (["Mon","Tue","Wed","Thu","Fri","Sat","Sun"] as const)[dow];
}

/** Last day of the given month (1-based). */
function daysInMonth(y: number, m: number) {
  return new Date(y, m, 0).getDate();
}


// ─── Page root ─────────────────────────────────────────────────────────

export default function CalendarPage() {
  const q = useCalendar();

  // Month being viewed — initialised to today's month on mount only,
  // so SSR + first CSR pass produce identical HTML (the cursor stays
  // null until useEffect runs).
  const [cursor, setCursor] = useState<{ y: number; m: number } | null>(null);
  useEffect(() => {
    const t = new Date();
    setCursor({ y: t.getFullYear(), m: t.getMonth() + 1 });
  }, []);

  return (
    <div className="space-y-6">
      <header className="flex items-end justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0 flex items-center gap-2">
            <CalendarRange className="h-6 w-6 text-brand-500" aria-hidden />
            Calendar
          </h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            Decide which weekdays are school days, mark holidays, and
            override individual dates (e.g. Saturday make-up classes).
          </p>
        </div>
      </header>

      <WorkingDaysCard data={q.data} loading={q.isLoading} />

      {cursor && (
        <MonthGrid
          y={cursor.y}
          m={cursor.m}
          onPrev={() => setCursor((c) => c && shiftMonth(c, -1))}
          onNext={() => setCursor((c) => c && shiftMonth(c, +1))}
          data={q.data}
          loading={q.isLoading}
        />
      )}

      <EntriesList data={q.data} loading={q.isLoading} />
    </div>
  );
}

function shiftMonth(c: { y: number; m: number }, delta: number) {
  const m = c.m + delta;
  if (m < 1)  return { y: c.y - 1, m: 12 };
  if (m > 12) return { y: c.y + 1, m: 1 };
  return { y: c.y, m };
}


// ─── Working-days picker ───────────────────────────────────────────────

type Snapshot = ReturnType<typeof useCalendar>["data"];

function WorkingDaysCard({ data, loading }: { data: Snapshot; loading: boolean }) {
  const m = useSetWorkingDays();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [msg,    setMsg]    = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  // Hydrate the chip selection from the server snapshot on first arrival.
  // After that, local edits stay until Save / Reset.
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    if (hydrated || !data) return;
    setPicked(new Set(data.workingDays));
    setHydrated(true);
  }, [data, hydrated]);

  const labels = data?.weekdayLabels ?? ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
  const dirty = useMemo(() => {
    if (!data) return false;
    const a = new Set(data.workingDays);
    if (a.size !== picked.size) return true;
    for (const d of a) if (!picked.has(d)) return true;
    return false;
  }, [data, picked]);

  function toggle(day: string) {
    setMsg(null);
    setPicked((prev) => {
      const next = new Set(prev);
      if (next.has(day)) next.delete(day);
      else next.add(day);
      return next;
    });
  }

  function save(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (picked.size === 0) {
      setMsg({ tone: "bad", text: "Pick at least one working day." });
      return;
    }
    // Send in canonical Mon-first order (matches what the server stores).
    const ordered = labels.filter((d) => picked.has(d));
    m.mutate(ordered, {
      onSuccess: () => setMsg({ tone: "ok",  text: "Weekly pattern saved." }),
      onError:   (e) => setMsg({ tone: "bad", text: e.message }),
    });
  }

  function reset() {
    if (!data) return;
    setPicked(new Set(data.workingDays));
    setMsg(null);
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Weekly working days</CardTitle>
          <CardSub>
            The baseline. Individual dates can still be overridden in the
            month grid below. Defaults to Mon–Fri on a fresh install.
          </CardSub>
        </div>
        {data && (
          <Badge tone="approved">
            {data.workingDays.length} day{data.workingDays.length === 1 ? "" : "s"}/wk
          </Badge>
        )}
      </CardHeader>
      <CardBody className="pt-3">
        {loading ? (
          <div className="h-10 rounded-md bg-surface-2 animate-pulse" />
        ) : (
          <form onSubmit={save} className="space-y-3">
            <div className="flex flex-wrap gap-2">
              {labels.map((day) => {
                const on = picked.has(day);
                return (
                  <button
                    key={day}
                    type="button"
                    onClick={() => toggle(day)}
                    aria-pressed={on}
                    className={
                      "px-3 py-2 rounded-md text-meta font-medium border transition-colors " +
                      "focus:outline-none focus:ring-2 focus:ring-brand-500/20 " +
                      (on
                        ? "bg-brand-500 text-text-on-brand border-brand-500 hover:bg-brand-600"
                        : "bg-surface text-text-2 border-border hover:border-brand-500/50")
                    }
                  >
                    {day}
                  </button>
                );
              })}
            </div>
            <div className="flex items-center gap-2">
              <Button type="submit" variant="primary" disabled={m.isPending || !dirty}>
                {m.isPending ? "Saving…" : dirty ? "Save pattern" : "Saved"}
              </Button>
              {dirty && (
                <Button type="button" variant="ghost" onClick={reset}>
                  Reset
                </Button>
              )}
            </div>
            {msg && <StatusLine msg={msg} onClear={() => setMsg(null)} />}
          </form>
        )}
      </CardBody>
    </Card>
  );
}


// ─── Month grid ────────────────────────────────────────────────────────

function MonthGrid({
  y, m,
  onPrev, onNext,
  data,
  loading,
}: {
  y: number; m: number;
  onPrev: () => void; onNext: () => void;
  data: Snapshot; loading: boolean;
}) {
  const workingSet = useMemo(
    () => new Set(data?.workingDays ?? ["Mon","Tue","Wed","Thu","Fri"]),
    [data?.workingDays],
  );
  // O(1) lookup of entry-by-date for the month grid.
  const byDate = useMemo(() => {
    const map = new Map<string, { kind: "holiday" | "working"; label: string }>();
    for (const e of data?.entries ?? []) map.set(e.date, e);
    return map;
  }, [data?.entries]);

  // Day cells — leading blanks so Mon is the first column.
  const total   = daysInMonth(y, m);
  const firstIso = isoOf(y, m, 1);
  const firstDow = (
    ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"] as const
  ).indexOf(weekdayOf(firstIso));
  const cells: Array<string | null> = [];
  for (let i = 0; i < firstDow; i++) cells.push(null);
  for (let d = 1; d <= total; d++)   cells.push(isoOf(y, m, d));

  const [picked, setPicked] = useState<string | null>(null);

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>
            {MONTH_NAMES[m - 1]} {y}
          </CardTitle>
          <CardSub>
            Click any day to mark or clear a holiday / working-day override.
          </CardSub>
        </div>
        <div className="flex items-center gap-1">
          <Button type="button" variant="ghost" onClick={onPrev} aria-label="Previous month">
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <Button type="button" variant="ghost" onClick={onNext} aria-label="Next month">
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      </CardHeader>
      <CardBody className="pt-3">
        {/* Weekday header row */}
        <div className="grid grid-cols-7 gap-1 mb-1 text-[11px] uppercase tracking-[0.05em] text-text-3 text-center">
          {(["Mon","Tue","Wed","Thu","Fri","Sat","Sun"] as const).map((d) => (
            <div key={d} className="py-1">{d}</div>
          ))}
        </div>
        {/* Day cells */}
        <div className="grid grid-cols-7 gap-1">
          {cells.map((iso, idx) => {
            if (iso === null) return <div key={`b${idx}`} className="h-16" />;
            const dow = weekdayOf(iso);
            const entry = byDate.get(iso);
            const weeklyWorking = workingSet.has(dow);
            const working = entry
              ? entry.kind === "working"
              : weeklyWorking;
            return (
              <button
                key={iso}
                type="button"
                onClick={() => setPicked(iso)}
                disabled={loading}
                aria-label={`${iso} — ${working ? "working day" : "non-working day"}${entry ? `: ${entry.label || entry.kind}` : ""}`}
                className={
                  "h-16 rounded-md border text-left p-2 transition-colors " +
                  "focus:outline-none focus:ring-2 focus:ring-brand-500/30 " +
                  (working
                    ? entry?.kind === "working"
                      ? "bg-success-50 border-success-500/40 text-success-700 hover:border-success-500"
                      : "bg-surface border-border text-text-1 hover:border-brand-500/50"
                    : entry?.kind === "holiday"
                      ? "bg-danger-50 border-danger-500/40 text-danger-700 hover:border-danger-500"
                      : "bg-surface-2 border-border-soft text-text-3 hover:border-border")
                }
              >
                <div className="text-meta font-semibold tabular leading-none">
                  {parseInt(iso.slice(-2), 10)}
                </div>
                {entry && (
                  <div className="text-[10px] mt-1 line-clamp-2 leading-tight">
                    {entry.label || entry.kind}
                  </div>
                )}
              </button>
            );
          })}
        </div>

        {/* Legend */}
        <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-text-3">
          <LegendDot tone="working"  label="Working day (weekly)" />
          <LegendDot tone="override" label="Override → working" />
          <LegendDot tone="holiday"  label="Holiday" />
          <LegendDot tone="weekend"  label="Non-working weekday" />
        </div>

        {picked && (
          <DayEditor
            iso={picked}
            workingSet={workingSet}
            current={byDate.get(picked)}
            onClose={() => setPicked(null)}
          />
        )}
      </CardBody>
    </Card>
  );
}

function LegendDot({ tone, label }: { tone: "working" | "override" | "holiday" | "weekend"; label: string }) {
  const c = {
    working:  "bg-surface border-border",
    override: "bg-success-50 border-success-500/40",
    holiday:  "bg-danger-50 border-danger-500/40",
    weekend:  "bg-surface-2 border-border-soft",
  }[tone];
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={"inline-block h-3 w-3 rounded-sm border " + c} aria-hidden />
      {label}
    </span>
  );
}


// ─── Day editor modal ──────────────────────────────────────────────────

function DayEditor({
  iso,
  workingSet,
  current,
  onClose,
}: {
  iso: string;
  workingSet: Set<string>;
  current?: { kind: "holiday" | "working"; label: string };
  onClose: () => void;
}) {
  const addHoliday  = useAddHoliday();
  const addOverride = useAddOverride();
  const remove      = useRemoveCalendarEntry();
  const [label, setLabel] = useState(current?.label ?? "");
  // Surface mutation errors instead of swallowing them. The previous
  // version only wired up onSuccess, so a 4xx/5xx response would close
  // the network round-trip silently and leave the modal open with no
  // visible reason — operators reasonably read that as "nothing
  // happened" and reported a save bug.
  const [err, setErr] = useState<string | null>(null);
  const dow      = weekdayOf(iso);
  const baseline = workingSet.has(dow);

  const pending = addHoliday.isPending || addOverride.isPending || remove.isPending;

  function markHoliday() {
    setErr(null);
    addHoliday.mutate(
      { date: iso, label: label.trim() },
      { onSuccess: onClose, onError: (e) => setErr(e.message) },
    );
  }
  function markWorking() {
    setErr(null);
    addOverride.mutate(
      { date: iso, label: label.trim() },
      { onSuccess: onClose, onError: (e) => setErr(e.message) },
    );
  }
  function clearEntry() {
    setErr(null);
    remove.mutate(iso, {
      onSuccess: onClose,
      onError: (e) => setErr(e.message),
    });
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="cal-day-title"
      className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4"
      onClick={(e) => { if (e.currentTarget === e.target) onClose(); }}
    >
      <div className="bg-surface border border-border rounded-xl shadow-xl w-full max-w-md p-5 space-y-4">
        <header>
          <h2 id="cal-day-title" className="text-h2 font-semibold text-text-1 m-0">
            {iso} <span className="text-text-3 font-normal text-meta">· {dow}</span>
          </h2>
          <p className="text-meta text-text-3 m-0 mt-1">
            Weekly baseline: <strong>{baseline ? "Working day" : "Non-working"}</strong>
            {current && (
              <> · Current override: <strong>{current.kind}</strong></>
            )}
          </p>
        </header>

        <label className="block">
          <div className="text-[11px] uppercase tracking-[0.05em] text-text-3 mb-1">
            Label (optional)
          </div>
          <input
            type="text"
            autoFocus
            value={label}
            maxLength={120}
            onChange={(e) => setLabel(e.target.value)}
            placeholder={baseline ? "e.g. Diwali, Founder's Day" : "e.g. Make-up class"}
            className="
              w-full px-3 py-2 bg-bg border border-border rounded-md text-meta
              focus:outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15
            "
          />
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <Button
            type="button"
            variant="ghost"
            disabled={pending}
            onClick={markHoliday}
            className="border border-danger-500/40 text-danger-700"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Mark as holiday
          </Button>
          <Button
            type="button"
            variant="primary"
            disabled={pending}
            onClick={markWorking}
          >
            <Plus className="h-3.5 w-3.5" />
            Mark as working
          </Button>
        </div>

        {current && (
          <Button
            type="button"
            variant="ghost"
            onClick={clearEntry}
            disabled={pending}
            className="w-full text-text-3 hover:text-danger-700"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clear override (revert to weekly baseline)
          </Button>
        )}

        {err && (
          <StatusLine msg={{ tone: "bad", text: err }} onClear={() => setErr(null)} />
        )}

        <div className="flex justify-end">
          <Button type="button" variant="ghost" onClick={onClose} disabled={pending}>
            Close
          </Button>
        </div>
      </div>
    </div>
  );
}


// ─── Entries list (collapsible audit view) ─────────────────────────────

function EntriesList({ data, loading }: { data: Snapshot; loading: boolean }) {
  const remove = useRemoveCalendarEntry();
  const rows   = data?.entries ?? [];

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>All overrides this year</CardTitle>
          <CardSub>
            Holiday + working-day overrides recorded for the active workbook,
            most recent first.
          </CardSub>
        </div>
        <Badge tone="neutral">{rows.length}</Badge>
      </CardHeader>
      <CardBody className="pt-3">
        {loading ? (
          <div className="h-16 rounded-md bg-surface-2 animate-pulse" />
        ) : rows.length === 0 ? (
          <div className="text-meta text-text-3 italic">
            No overrides yet. Click any day in the grid above to add one.
          </div>
        ) : (
          <ul className="divide-y divide-border-soft">
            {[...rows].reverse().map((r) => (
              <li key={r.date} className="py-2 flex items-center gap-3">
                <div className="font-mono text-meta text-text-1 w-24 tabular">
                  {r.date}
                </div>
                <Badge tone={r.kind === "holiday" ? "absent" : "approved"}>
                  {r.kind}
                </Badge>
                <div className="flex-1 truncate text-meta text-text-2">
                  {r.label || <span className="text-text-3 italic">(no label)</span>}
                </div>
                <div className="text-[11px] text-text-3 hidden md:block">
                  by {r.createdBy || "—"}
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  className="text-danger-500 hover:text-danger-700"
                  onClick={() => remove.mutate(r.date)}
                  disabled={remove.isPending}
                  aria-label={`Remove override for ${r.date}`}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}


// ─── Inline status line (mirrors the one on /settings) ─────────────────

function StatusLine(
  { msg, onClear }: { msg: { tone: "ok" | "bad"; text: string }; onClear?: () => void },
) {
  useEffect(() => {
    if (!msg || msg.tone !== "ok" || !onClear) return;
    const t = window.setTimeout(onClear, 4000);
    return () => window.clearTimeout(t);
  }, [msg, onClear]);

  const Icon = msg.tone === "ok" ? CheckCircle2 : AlertCircle;
  return (
    <div
      role="status"
      aria-live="polite"
      className={
        "mt-3 inline-flex items-start gap-2 px-3 py-2 rounded-md ring-1 text-meta " +
        (msg.tone === "ok"
          ? "bg-success-50 text-success-700 ring-success-500/20"
          : "bg-danger-50 text-danger-700 ring-danger-500/20")
      }
    >
      <Icon className="h-4 w-4 mt-[1px] shrink-0" aria-hidden />
      <span>{msg.text}</span>
    </div>
  );
}
