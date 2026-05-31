/**
 * Mock data for the v2.1 skeleton. Replaces every `api.*` call until
 * the Flask backend exposes the /api/v1/* JSON endpoints proposed in
 * ATTENDANCE_OS_DESIGN.md §14.2. Swap this module for `api` once the
 * backend wrappers land.
 */
import type { Student, AttendanceRow, ScanResult } from "@/lib/api";

export const tenant = {
  // Neutral placeholders — used only when the backend is offline.
  // The live UI pulls real values from /api/v1/tenant + /api/v1/me.
  name: "School",
  academicYear: "—",
};

export const me = {
  name: "Operator",
  initials: "OP",
  role: "admin" as const,
};

export const kpis = {
  present: { value: 412, deltaPct: 0.96, vs: "yesterday" },
  absent:  { value: 18,  delta: -4,     vs: "yesterday" },
  late:    { value: 5,                  vs: "steady" },
  atRisk:  { value: 3,                  hint: "Likely to be absent tomorrow" },
};

/** 30-day attendance density 0..4 — drives the heatmap. */
export const heatmap30: Array<{ level: 0 | 1 | 2 | 3 | 4; missed?: boolean }> = (() => {
  let s = 7;
  const rand = () => {
    s = (s * 9301 + 49297) % 233280;
    return s / 233280;
  };
  return Array.from({ length: 30 }, () => {
    const r = rand();
    if (r < 0.05) return { level: 0 as const, missed: true };
    if (r < 0.15) return { level: 1 as const };
    if (r < 0.35) return { level: 2 as const };
    if (r < 0.7)  return { level: 3 as const };
    return { level: 4 as const };
  });
})();

export const recentAbsences = [
  { id: "1042", initials: "AK", name: "Asha Kumar",  meta: "10-A · 2 days · Illness",  status: "pending"  as const },
  { id: "1041", initials: "JS", name: "John Smith",  meta: "10-B · 1 day · Family",   status: "approved" as const },
  { id: "1040", initials: "LP", name: "Liam Park",   meta: "10-A · 5 hrs · Other",    status: "pending"  as const },
  { id: "1039", initials: "MN", name: "Maya Nair",   meta: "9-C · 1 day · Religious", status: "approved" as const },
];

export const parentActivity = [
  { count: 12, tone: "info"    as const, title: "Leave requests submitted", meta: "From 11 parents · 4 awaiting decision" },
  { count: 28, tone: "success" as const, title: "Parent acknowledgements",  meta: "Read announcements + responses" },
  { count: 3,  tone: "warning" as const, title: "Document uploads pending review", meta: "Doctor's notes for ongoing absences" },
  { count: 6,  tone: "brand"   as const, title: "Push notifications delivered",   meta: "98% delivery rate" },
];

export const counters = {
  present: 22,
  absent: 0,
  late: 0,
  unmarked: 10,
};

export const lastScan: ScanResult = {
  status: "present",
  message: "Alice Kumar marked present at 08:14:23.",
  student: {
    StudentID: "S0014",
    Name: "Alice Kumar",
    Class: "10-A",
    ParentName: "Mary Kumar",
    Phone: "+1 555 0014",
    Age: 15,
  },
  date: "2026-05-12",
  time: "08:14:23",
};

export const sampleStudents: Student[] = [
  { StudentID: "S0014", Name: "Alice Kumar", Class: "10-A",
    ParentName: "Mary Kumar",  Phone: "+1 555 0014", Age: 15,
    EnrolledNextYear: "Yes" },
  { StudentID: "S0015", Name: "Bob Lee",     Class: "10-A",
    ParentName: "John Lee",    Phone: "+1 555 0015", Age: 16,
    EnrolledNextYear: "Yes" },
  { StudentID: "S0016", Name: "Carla Reed",  Class: "10-B",
    ParentName: "Eve Reed",    Phone: "+1 555 0016", Age: 14,
    EnrolledNextYear: "No" },
];
