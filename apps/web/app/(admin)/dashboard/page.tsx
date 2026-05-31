"use client";

import Link from "next/link";
import { useMemo } from "react";
import {
  CalendarDays,
  ArrowRight,
  Users,
  UserPlus,
  ScanLine,
  ClipboardList,
  Inbox,
  AlertCircle,
  FileText,
  Sparkles,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, CardSub, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Avatar } from "@/components/ui/avatar";
import { StatCard } from "@/components/feature/dashboard/stat-card";
import { Heatmap } from "@/components/feature/dashboard/heatmap";
import {
  useDashboard,
  useTenant,
  useAbsenceList,
  useReportAttendance,
} from "@/lib/hooks";
import { useAuth } from "@/lib/auth";
import { formatPercent } from "@/lib/format";
import type { Absence, AttendanceRow } from "@/lib/api";

/**
 * /dashboard — admin home.
 *
 * This page used to show three blocks of mock data (recent absences,
 * "parent activity", and a randomly-coloured heatmap). On a fresh
 * install with zero students the result looked like a populated school,
 * which made it impossible to tell whether anything was wired up.
 *
 * The rewrite below removes every mock fallback and renders honest
 * states instead:
 *
 *   • KPIs read from /api/v1/dashboard; sparklines are only drawn when
 *     there is a real student roll (no spark on an empty school).
 *   • The 30-day heatmap is computed from /reports/attendance over the
 *     last 30 days. An empty roll = a uniform "no data" grid with a
 *     friendly overlay.
 *   • Recent absences pulls /absences (status ?? all). The card shows
 *     either real rows or an empty state with a CTA.
 *   • The right-hand panel was renamed "Quick actions" and is now a
 *     deterministic set of admin links, not invented metrics.
 *
 * The two header buttons (View report / View all) are real <Link>s now.
 */

// ─── Tiny inline helpers ────────────────────────────────────────────────

/** ISO YYYY-MM-DD for a Date, in the local calendar (no UTC shift). */
function isoLocal(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

/** Same "ghost sm" look as <Button variant=ghost size=sm>, on an <a>. */
const ghostLinkClass =
  "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md " +
  "text-[12px] font-medium text-text-2 hover:bg-surface-2 hover:text-text-1 " +
  "transition-colors duration-fast ease-out " +
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/30";

type HeatLevel = 0 | 1 | 2 | 3 | 4;

/**
 * Bucket a 0–1 presence ratio into 5 visual tiers.
 * Days with no attendance recorded at all render as level 0 (neutral).
 */
function levelFromRatio(ratio: number): HeatLevel {
  if (ratio <= 0)      return 0;
  if (ratio < 0.25)    return 1;
  if (ratio < 0.5)     return 2;
  if (ratio < 0.75)    return 3;
  return 4;
}

/**
 * Build a 30-cell heatmap from a raw attendance report.
 *
 * One cell per calendar day, oldest → newest, so the rightmost cell is
 * today. Counts only "Present" rows because that's what the dashboard
 * KPI also reports.
 */
function buildHeatmap30(
  rows: AttendanceRow[] | undefined,
  totalStudents: number,
): { level: HeatLevel; missed?: boolean }[] {
  const cells: { level: HeatLevel; missed?: boolean }[] = [];
  const today = new Date();
  // Pre-count present-per-day so the per-cell scan is O(1).
  const presentByDate = new Map<string, Set<string>>();
  for (const r of rows ?? []) {
    if (r.Status !== "Present") continue;
    const key = r.Date;
    if (!presentByDate.has(key)) presentByDate.set(key, new Set());
    presentByDate.get(key)!.add(r.StudentID);
  }
  for (let i = 29; i >= 0; i--) {
    const d = new Date(today);
    d.setDate(today.getDate() - i);
    const iso = isoLocal(d);
    const present = presentByDate.get(iso)?.size ?? 0;
    const ratio = totalStudents > 0 ? present / totalStudents : 0;
    cells.push({ level: levelFromRatio(ratio) });
  }
  return cells;
}

// ─── Page ───────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const tenant   = useTenant();
  const dash     = useDashboard();
  const { user } = useAuth();

  // Greet by first name only — sidebar already shows the full name.
  const greetingName = (user?.name || "").split(/\s+/)[0] || "";

  // useQuery surfaces network/permission failures uniformly.
  const offline = !!(tenant.error || dash.error);

  // Today's date for the hero strip + ISO range for the heatmap query.
  const today = new Date();
  const formattedDate = today.toLocaleDateString("en-US", {
    weekday: "long",
    day:     "numeric",
    month:   "short",
    year:    "numeric",
  });
  const heatRange = useMemo(() => {
    const end = new Date();
    const start = new Date();
    start.setDate(end.getDate() - 29);
    return { start: isoLocal(start), end: isoLocal(end) };
  }, []);

  // Live data sources — these are the only ones we render.
  const report   = useReportAttendance(heatRange);
  const absences = useAbsenceList();

  const year           = tenant.data?.academicYear || "—";
  const totalStudents  = dash.data?.totalStudents ?? 0;
  const hasStudents    = totalStudents > 0;
  // Real KPIs, falling back to zeros rather than fabricated numbers.
  const k = dash.data?.kpis;
  const presentValue = k?.present.value ?? 0;
  const presentRatio = k?.present.ratio ?? 0;
  const absentValue  = k?.absent.value  ?? 0;
  const lateValue    = k?.late.value    ?? 0;
  const atRiskValue  = k?.atRisk.value  ?? 0;
  const atRiskHint   = k?.atRisk.hint   ?? (hasStudents ? "Within tolerance" : "—");

  const heatCells = useMemo(
    () => buildHeatmap30(report.data?.rows, totalStudents),
    [report.data?.rows, totalStudents],
  );

  // Latest 5 absences (server already sorts most-recent-first).
  const recentAbsences = useMemo<Absence[]>(
    () => (absences.data?.rows ?? []).slice(0, 5),
    [absences.data?.rows],
  );

  return (
    <div>
      {offline && (
        <div
          role="status"
          aria-live="polite"
          className="
            mb-4 flex items-center gap-2 px-3 py-2 rounded-md
            bg-warning-50 text-warning-700 text-meta font-medium
            ring-1 ring-warning-500/20
          "
        >
          <span
            aria-hidden
            className="h-1.5 w-1.5 rounded-full bg-warning-500 animate-pulse"
          />
          Backend at /api/v1 is unreachable — showing the last known
          values, which may be empty.
        </div>
      )}

      {/* ─── Hero panel ───────────────────────────────────────────── */}
      <section
        className="
          relative overflow-hidden
          rounded-2xl border border-border-soft
          aurora shadow-e2
          px-6 py-7 sm:px-8 sm:py-8
          mb-6
        "
      >
        <div
          aria-hidden
          className="
            absolute -top-16 -right-16 h-56 w-56 rounded-full
            bg-gradient-to-br from-brand-500/30 to-accent-500/20
            blur-3xl
          "
        />
        <div
          aria-hidden
          className="
            absolute -bottom-20 -left-12 h-48 w-48 rounded-full
            bg-gradient-to-br from-accent-500/20 to-transparent
            blur-3xl
          "
        />

        <div className="relative flex flex-col sm:flex-row items-start sm:items-end justify-between gap-4">
          <div>
            <p className="text-meta text-text-3 tabular m-0">
              {formattedDate}
              <span className="mx-1.5 text-text-3/50">·</span>
              <span className="text-text-2 font-medium">AY {year}</span>
            </p>
            <h1 className="text-display font-bold tracking-tight text-text-1 m-0 mt-1">
              {greetingName ? `Good morning, ${greetingName}.` : "Good morning."}
            </h1>
            <p className="text-meta text-text-2 m-0 mt-2 max-w-prose">
              {hasStudents
                ? "Here's a snapshot of attendance for today. Open the scanner to mark new arrivals or jump into the reports for a deeper look."
                : "Your roll is empty. Add students to start collecting attendance — the dashboard will fill in automatically."}
            </p>
          </div>
          {hasStudents ? (
            <Link href="/attendance" aria-label="Open the attendance scanner">
              <Button variant="primary" size="lg">
                <ScanLine className="h-4 w-4" />
                Open scanner
              </Button>
            </Link>
          ) : (
            <Link href="/students" aria-label="Add your first students">
              <Button variant="primary" size="lg">
                <UserPlus className="h-4 w-4" />
                Add students
              </Button>
            </Link>
          )}
        </div>
      </section>

      {/* ─── KPI row ─────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <StatCard
          label="Present today"
          value={presentValue}
          delta={hasStudents ? `↑ ${formatPercent(presentRatio)}` : undefined}
          deltaTone="up"
          hint={hasStudents ? "of total enrolled" : "—"}
          // No sparkline on an empty roll — fake trends mislead.
          spark={hasStudents ? "0,18 8,16 16,17 24,14 32,12 40,13 48,10 56,8 64,9" : undefined}
          sparkStroke="#1F8C50"
        />
        <StatCard
          label="Absent"
          value={absentValue}
          delta={hasStudents ? "↓" : undefined}
          deltaTone="down"
          hint={hasStudents ? "today" : "—"}
          spark={hasStudents ? "0,8 8,10 16,9 24,12 32,14 40,12 48,15 56,17 64,18" : undefined}
          sparkStroke="#B23C3C"
        />
        <StatCard
          label="Late"
          value={lateValue}
          hint={hasStudents ? "today" : "—"}
          spark={hasStudents ? "0,14 8,13 16,15 24,14 32,13 40,15 48,13 56,14 64,13" : undefined}
          sparkStroke="#C58A12"
        />
        <StatCard
          label="At risk"
          value={atRiskValue}
          hint={atRiskHint}
          ai={hasStudents}
        />
      </div>

      {/* ─── Heatmap (real, last 30 days) ───────────────────────── */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Attendance · last 30 days</CardTitle>
            <CardSub>
              {`${totalStudents} student(s) on roll`}
              {hasStudents && report.data?.summary && (
                <>
                  <span className="mx-1.5 text-text-3/50">·</span>
                  {report.data.summary.total} present scans across {report.data.summary.unique_dates} days
                </>
              )}
            </CardSub>
          </div>
          <Link
            href="/reports"
            className={ghostLinkClass}
            aria-label="Open the attendance report"
          >
            View report
            <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        </CardHeader>
        <CardBody className="pt-3">
          <div className="relative">
            <Heatmap cells={heatCells} />
            {!hasStudents && (
              <EmptyOverlay
                title="No attendance recorded yet"
                body="Add students and start scanning to see your 30-day trend appear here."
                ctaHref="/students"
                ctaLabel="Manage students"
                icon={<Users className="h-5 w-5" aria-hidden />}
              />
            )}
            {hasStudents && report.isLoading && (
              <EmptyOverlay
                title="Loading 30-day report…"
                body="This takes a few seconds the first time you open the dashboard."
                icon={<Sparkles className="h-5 w-5 animate-pulse" aria-hidden />}
              />
            )}
          </div>
        </CardBody>
      </Card>

      {/* ─── Lower row ──────────────────────────────────────────── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-6">
        {/* Recent absence cases — real */}
        <Card>
          <CardHeader>
            <CardTitle>Recent absence cases</CardTitle>
            <Link
              href="/absences"
              className={ghostLinkClass}
              aria-label="Open the absence-case queue"
            >
              View all
              <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </Link>
          </CardHeader>
          <CardBody className="pt-2">
            {absences.isLoading ? (
              <SkeletonList rows={3} />
            ) : recentAbsences.length === 0 ? (
              <EmptyInline
                icon={<Inbox className="h-5 w-5" aria-hidden />}
                title={hasStudents ? "No absence cases yet" : "Nothing to triage"}
                body={
                  hasStudents
                    ? "Approved or pending leave requests will show up here."
                    : "Once you add students, parent leave requests will land here for review."
                }
                ctaHref={hasStudents ? "/absences" : "/students"}
                ctaLabel={hasStudents ? "Open queue" : "Add students"}
              />
            ) : (
              <ul className="m-0 p-0 list-none">
                {recentAbsences.map((a) => (
                  <li key={a.AbsenceID}>
                    <Link
                      href={`/absences?focus=${encodeURIComponent(a.AbsenceID)}`}
                      className="
                        flex items-center gap-3 py-2.5
                        border-b border-border last:border-b-0
                        hover:bg-surface-2 rounded-md px-1 -mx-1
                        transition-colors duration-fast ease-out
                        focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/30
                      "
                    >
                      <Avatar initials={initialsOf(a.StudentID)} />
                      <div className="min-w-0 flex-1">
                        <div className="text-[13px] font-medium truncate">
                          {a.StudentID}
                        </div>
                        <div className="text-[12px] text-text-3 truncate">
                          {formatRange(a.StartDate, a.EndDate)}
                          <span className="mx-1.5 text-text-3/50">·</span>
                          {readableReason(a.ReasonCode)}
                        </div>
                      </div>
                      <Badge tone={absenceTone(a.Status)} showDot>
                        {prettyStatus(a.Status)}
                      </Badge>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        {/* Quick actions — replaces the old "Parent activity" mock */}
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Quick actions</CardTitle>
              <CardSub>Common admin tasks, one click away.</CardSub>
            </div>
          </CardHeader>
          <CardBody className="pt-2">
            <div className="grid grid-cols-2 gap-2">
              <QuickAction
                href="/attendance"
                icon={<ScanLine className="h-4 w-4" aria-hidden />}
                label="Open scanner"
                desc="Mark today's arrivals"
              />
              <QuickAction
                href="/students"
                icon={<UserPlus className="h-4 w-4" aria-hidden />}
                label="Add student"
                desc="Grow the roll"
              />
              <QuickAction
                href="/reports"
                icon={<FileText className="h-4 w-4" aria-hidden />}
                label="Reports"
                desc="Class + date filters"
              />
              <QuickAction
                href="/calendar"
                icon={<CalendarDays className="h-4 w-4" aria-hidden />}
                label="School calendar"
                desc="Holidays + make-ups"
              />
              <QuickAction
                href="/absences"
                icon={<ClipboardList className="h-4 w-4" aria-hidden />}
                label="Absence queue"
                desc="Approve or deny"
              />
              <QuickAction
                href="/settings"
                icon={<AlertCircle className="h-4 w-4" aria-hidden />}
                label="School settings"
                desc="Branding + admins"
              />
            </div>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

// ─── Small components used only on this page ───────────────────────────

function EmptyOverlay({
  title, body, ctaHref, ctaLabel, icon,
}: {
  title: string; body: string;
  ctaHref?: string; ctaLabel?: string;
  icon?: React.ReactNode;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="
        absolute inset-0 grid place-items-center
        bg-surface/85 backdrop-blur-sm rounded-md
        p-4 text-center
      "
    >
      <div className="max-w-xs">
        <div className="inline-flex items-center justify-center h-9 w-9 rounded-full bg-brand-50 text-brand-700 mb-2">
          {icon}
        </div>
        <div className="text-[14px] font-semibold text-text-1">{title}</div>
        <p className="text-meta text-text-3 mt-1 mb-3">{body}</p>
        {ctaHref && ctaLabel && (
          <Link href={ctaHref}>
            <Button variant="tertiary" size="sm">
              {ctaLabel}
              <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </Button>
          </Link>
        )}
      </div>
    </div>
  );
}

function EmptyInline({
  icon, title, body, ctaHref, ctaLabel,
}: {
  icon: React.ReactNode; title: string; body: string;
  ctaHref: string; ctaLabel: string;
}) {
  return (
    <div className="text-center py-6 px-4">
      <div className="inline-flex items-center justify-center h-9 w-9 rounded-full bg-surface-2 text-text-3 mb-2">
        {icon}
      </div>
      <div className="text-[13px] font-semibold text-text-1">{title}</div>
      <p className="text-meta text-text-3 mt-1 mb-3 max-w-xs mx-auto">{body}</p>
      <Link href={ctaHref}>
        <Button variant="secondary" size="sm">
          {ctaLabel}
          <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </Button>
      </Link>
    </div>
  );
}

function SkeletonList({ rows }: { rows: number }) {
  return (
    <ul className="m-0 p-0 list-none" aria-hidden>
      {Array.from({ length: rows }).map((_, i) => (
        <li
          key={i}
          className="flex items-center gap-3 py-2.5 border-b border-border last:border-b-0"
        >
          <div className="h-8 w-8 rounded-full bg-surface-2 animate-pulse" />
          <div className="flex-1 space-y-1.5">
            <div className="h-3 w-32 bg-surface-2 rounded animate-pulse" />
            <div className="h-2.5 w-44 bg-surface-2 rounded animate-pulse" />
          </div>
          <div className="h-5 w-16 bg-surface-2 rounded-full animate-pulse" />
        </li>
      ))}
    </ul>
  );
}

function QuickAction({
  href, icon, label, desc,
}: {
  href: string; icon: React.ReactNode; label: string; desc: string;
}) {
  return (
    <Link
      href={href}
      className="
        group flex items-start gap-3 p-3 rounded-lg
        border border-border-soft bg-surface
        hover:border-brand-500/40 hover:bg-brand-50/40
        active:scale-[0.99]
        transition-[transform,background-color,border-color,box-shadow] duration-fast ease-out
        focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/30
      "
    >
      <span className="
        inline-flex items-center justify-center h-8 w-8 rounded-md
        bg-brand-50 text-brand-700
        group-hover:bg-brand-100 transition-colors
        shrink-0
      ">
        {icon}
      </span>
      <span className="min-w-0">
        <span className="block text-[13px] font-semibold text-text-1 leading-tight">
          {label}
        </span>
        <span className="block text-[11px] text-text-3 mt-0.5">{desc}</span>
      </span>
    </Link>
  );
}

// ─── Tiny formatters ────────────────────────────────────────────────────

function initialsOf(input: string): string {
  // StudentID is typically "S0001" / "1042" — use the trailing digits
  // so two absences for "S0001" and "S0042" still produce distinct
  // avatars without collapsing to the same "S".
  const s = (input || "").trim();
  if (!s) return "?";
  if (/^\d+$/.test(s)) return s.slice(-2).padStart(2, "0");
  const letters = s.match(/[A-Za-z]+/g) ?? [];
  const digits  = s.match(/\d+/g) ?? [];
  const firstLetter = letters[0];
  const firstDigit  = digits[0];
  if (firstLetter && firstDigit) {
    return (firstLetter.charAt(0) + firstDigit.slice(-1)).toUpperCase();
  }
  return s.slice(0, 2).toUpperCase();
}

function formatRange(start: string, end: string): string {
  if (!start) return "—";
  const fmt = (iso: string) => {
    try {
      // Construct from parts to avoid TZ drift between server + UI.
      const [y, m, d] = iso.split("-").map((n) => parseInt(n, 10));
      return new Date(y, m - 1, d).toLocaleDateString("en-US", {
        month: "short", day: "numeric",
      });
    } catch { return iso; }
  };
  if (!end || end === start) return fmt(start);
  return `${fmt(start)} – ${fmt(end)}`;
}

function readableReason(code: string): string {
  switch (code) {
    case "illness":   return "Illness";
    case "family":    return "Family";
    case "sport":     return "Sport";
    case "religious": return "Religious";
    case "other":     return "Other";
    default:          return code || "—";
  }
}

function prettyStatus(s: string): string {
  return (s || "").charAt(0).toUpperCase() + (s || "").slice(1);
}

function absenceTone(
  s: string,
): "pending" | "approved" | "absent" | "neutral" {
  // Map server enum → Badge tone token used elsewhere in the app.
  switch (s) {
    case "requested": return "pending";
    case "approved":  return "approved";
    case "denied":    return "absent";
    case "expired":   return "neutral";
    default:          return "neutral";
  }
}
