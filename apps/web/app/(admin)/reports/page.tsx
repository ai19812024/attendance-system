"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Download, BarChart3, Cake } from "lucide-react";
import { Card, CardBody, CardHeader, CardSub, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useReportAttendance, useReportBirthdays, useTenant } from "@/lib/hooks";

type Tab = "attendance" | "birthdays";

export default function ReportsPage() {
  const tenant = useTenant();
  const [tab, setTab] = useState<Tab>("attendance");

  return (
    <div>
      <div className="flex items-end justify-between mb-6">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">
            Reports
          </h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            AY {tenant.data?.academicYear || "—"} · backed by live Excel data
          </p>
        </div>
      </div>

      {/* Tab bar */}
      <div className="flex items-center gap-1 mb-4 border-b border-border">
        <TabBtn active={tab === "attendance"} onClick={() => setTab("attendance")}>
          <BarChart3 className="h-3.5 w-3.5" /> Attendance
        </TabBtn>
        <TabBtn active={tab === "birthdays"} onClick={() => setTab("birthdays")}>
          <Cake className="h-3.5 w-3.5" /> Birthdays
        </TabBtn>
      </div>

      {tab === "attendance" ? <AttendanceReport /> : <BirthdaysReport />}
    </div>
  );
}

// ── tab button ─────────────────────────────────────────────────────────────
function TabBtn({
  active, onClick, children,
}: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={
        "inline-flex items-center gap-1.5 px-3 py-2 text-meta font-medium " +
        "border-b-2 -mb-px transition-colors duration-fast ease-out " +
        (active
          ? "border-brand-500 text-text-1"
          : "border-transparent text-text-3 hover:text-text-1")
      }
    >
      {children}
    </button>
  );
}

// ── Attendance subtab ──────────────────────────────────────────────────────
function AttendanceReport() {
  // Default date range = last 7 days. Computed in useEffect rather
  // than at render time so SSR HTML and the first CSR render are
  // byte-identical — otherwise SSR and CSR can disagree across a UTC
  // midnight boundary and React reports a hydration mismatch on the
  // input's `value` attribute. Starting empty + populating on mount
  // is the standard "client-only default" pattern.
  const [start, setStart] = useState<string>("");
  const [end,   setEnd]   = useState<string>("");
  const [cls,   setCls]   = useState("");
  const [sid,   setSid]   = useState("");

  useEffect(() => {
    const today    = new Date().toISOString().slice(0, 10);
    const sevenAgo = new Date(Date.now() - 7 * 24 * 60 * 60 * 1000)
      .toISOString().slice(0, 10);
    setStart(sevenAgo);
    setEnd(today);
  }, []);

  const filters = useMemo(() => {
    const f: Record<string, string> = {};
    if (start) f.start = start;
    if (end)   f.end   = end;
    if (cls)   f.class = cls;
    if (sid)   f.student_id = sid;
    return f;
  }, [start, end, cls, sid]);

  const q = useReportAttendance(filters);

  // Export URL hits the legacy Flask handler (already produces .xlsx).
  const exportHref = useMemo(() => {
    const qs = new URLSearchParams(filters);
    return `http://localhost:5000/reports/export.xlsx?${qs.toString()}`;
  }, [filters]);

  const rows    = q.data?.rows ?? [];
  const summary = q.data?.summary;
  const classes = q.data?.classes ?? [];

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Attendance log</CardTitle>
          <CardSub>
            {summary
              ? `${summary.total} row(s) · ${summary.unique_students} student(s) · ${summary.unique_dates} day(s)`
              : "Pick a date range and class to query"}
          </CardSub>
        </div>
        <Link href={exportHref} target="_blank" rel="noreferrer noopener">
          <Button variant="secondary" size="sm">
            <Download className="h-3.5 w-3.5" />
            Export .xlsx
          </Button>
        </Link>
      </CardHeader>
      <CardBody className="pt-3">
        {/* Filter bar */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
          <Field label="Start">
            <input type="date" value={start} onChange={(e) => setStart(e.target.value)}
                   className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500" />
          </Field>
          <Field label="End">
            <input type="date" value={end} onChange={(e) => setEnd(e.target.value)}
                   className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500" />
          </Field>
          <Field label="Class">
            <select value={cls} onChange={(e) => setCls(e.target.value)}
                    className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500">
              <option value="">All</option>
              {classes.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </Field>
          <Field label="Student ID">
            <input type="text" value={sid} placeholder="e.g. S001"
                   onChange={(e) => setSid(e.target.value)}
                   className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta font-mono focus:outline-none focus:border-brand-500" />
          </Field>
        </div>

        {q.isLoading ? (
          <div className="py-8 text-center text-text-3 text-meta">Loading…</div>
        ) : q.error ? (
          <div className="py-8 text-center text-danger-500 text-meta">
            {(q.error as Error).message}
          </div>
        ) : rows.length === 0 ? (
          <div className="py-8 text-center text-text-3 text-meta">No rows match.</div>
        ) : (
          <>
            {q.data?.truncated && (
              <div className="mb-2 px-3 py-2 rounded-sm bg-warning-50 text-warning-500 text-meta">
                Showing the first {rows.length} rows — refine filters for an exact view, or use Export to get the full set.
              </div>
            )}
            <div className="overflow-x-auto -mx-1 max-h-[60vh]">
              <table className="w-full text-meta">
                <thead className="sticky top-0 bg-surface">
                  <tr className="text-left text-text-3 text-[11px] uppercase tracking-[0.05em] border-b border-border">
                    <th className="py-2 px-2 font-medium">Date</th>
                    <th className="py-2 px-2 font-medium">Time</th>
                    <th className="py-2 px-2 font-medium">Student</th>
                    <th className="py-2 px-2 font-medium">Class</th>
                    <th className="py-2 px-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={`${r.StudentID}-${r.Date}-${i}`}
                        className="border-b border-border last:border-b-0 hover:bg-surface-2">
                      <td className="py-1.5 px-2 tabular text-text-2">{r.Date}</td>
                      <td className="py-1.5 px-2 tabular text-text-2">{r.Time}</td>
                      <td className="py-1.5 px-2">
                        <span className="font-mono tabular text-text-3 mr-2">{r.StudentID}</span>
                        {r.Name}
                      </td>
                      <td className="py-1.5 px-2 text-text-2">{r.Class}</td>
                      <td className="py-1.5 px-2"><StatusBadge status={r.Status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </CardBody>
    </Card>
  );
}

// ── Birthdays subtab ───────────────────────────────────────────────────────
function BirthdaysReport() {
  const now = new Date();
  const [month, setMonth] = useState(now.getMonth() + 1);
  const q = useReportBirthdays(month);
  const rows = q.data?.rows ?? [];

  const monthName = new Date(2000, month - 1, 1).toLocaleDateString("en-US", { month: "long" });

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Birthdays in {monthName}</CardTitle>
          <CardSub>{rows.length} student(s)</CardSub>
        </div>
        <div className="flex items-center gap-2">
          <select value={month} onChange={(e) => setMonth(Number(e.target.value))}
                  className="px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500">
            {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
              <option key={m} value={m}>
                {new Date(2000, m - 1, 1).toLocaleDateString("en-US", { month: "long" })}
              </option>
            ))}
          </select>
          <Link
            href={`http://localhost:5000/reports/birthdays/export.xlsx?month=${month}`}
            target="_blank" rel="noreferrer noopener">
            <Button variant="secondary" size="sm">
              <Download className="h-3.5 w-3.5" />
              .xlsx
            </Button>
          </Link>
          <Link
            href={`http://localhost:5000/reports/birthdays/cards.zip?month=${month}`}
            target="_blank" rel="noreferrer noopener">
            <Button variant="secondary" size="sm">
              <Download className="h-3.5 w-3.5" />
              Cards (.zip)
            </Button>
          </Link>
        </div>
      </CardHeader>
      <CardBody className="pt-3">
        {q.isLoading ? (
          <div className="py-8 text-center text-text-3 text-meta">Loading…</div>
        ) : q.error ? (
          <div className="py-8 text-center text-danger-500 text-meta">
            {(q.error as Error).message}
          </div>
        ) : rows.length === 0 ? (
          <div className="py-8 text-center text-text-3 text-meta">No birthdays in {monthName}.</div>
        ) : (
          <div className="overflow-x-auto -mx-1">
            <table className="w-full text-meta">
              <thead>
                <tr className="text-left text-text-3 text-[11px] uppercase tracking-[0.05em] border-b border-border">
                  <th className="py-2 px-2 font-medium">ID</th>
                  <th className="py-2 px-2 font-medium">Name</th>
                  <th className="py-2 px-2 font-medium">Class</th>
                  <th className="py-2 px-2 font-medium">Age</th>
                  <th className="py-2 px-2 font-medium">Parent</th>
                  <th className="py-2 px-2 font-medium">Phone</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.StudentID} className="border-b border-border last:border-b-0 hover:bg-surface-2">
                    <td className="py-1.5 px-2 font-mono tabular text-text-2">{r.StudentID}</td>
                    <td className="py-1.5 px-2">
                      <Link href={`/students/${encodeURIComponent(r.StudentID)}`} className="hover:underline">
                        {r.Name}
                      </Link>
                    </td>
                    <td className="py-1.5 px-2 text-text-2">{r.Class}</td>
                    <td className="py-1.5 px-2 tabular">{r.Age == null ? "—" : r.Age}</td>
                    <td className="py-1.5 px-2 text-text-2">{r.ParentName || "—"}</td>
                    <td className="py-1.5 px-2 tabular text-text-2">{r.Phone || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardBody>
    </Card>
  );
}

// ── helpers ────────────────────────────────────────────────────────────────
function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <div className="text-[11px] uppercase tracking-[0.05em] text-text-3 mb-1">{label}</div>
      {children}
    </label>
  );
}

function StatusBadge({ status }: { status: string }) {
  if (status === "Present")  return <Badge tone="approved">Present</Badge>;
  if (status === "Late")     return <Badge tone="pending">Late</Badge>;
  if (status === "Excused")  return <Badge tone="pending">Excused</Badge>;
  return <Badge tone="absent">{status || "—"}</Badge>;
}
