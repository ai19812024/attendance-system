/**
 * Typed client for the Flask /api/v1/* JSON layer.
 *
 * The browser talks to /api/v1/* on its own origin; Next.js's rewrite
 * (next.config.mjs) proxies that to the Flask backend during dev.
 * Session cookies + CSRF therefore live on a single origin from the
 * browser's perspective — no CORS plumbing required.
 *
 * Error shape from server (uniform):
 *   { "error": { "code": "csrf_failed", "message": "..." } }
 */

export interface Student {
  StudentID: string;
  Name: string;
  Class: string;
  ParentName: string;
  Phone: string;
  ParentEmail?: string;
  AddressLine1?: string;
  AddressLine2?: string;
  ApartmentNumber?: string;
  City?: string;
  State?: string;
  ZipCode?: string;
  Country?: string;
  /** Set on edit-only views. Read responses strip it; use Age instead. */
  DateOfBirth?: string;
  Age?: number | null;
  EnrolledNextYear?: "Yes" | "No";
}

export interface AttendanceRow {
  StudentID: string;
  Name: string;
  Class: string;
  Date: string;
  Time: string;
  Status: "Present" | "Absent" | "Late" | "Excused";
}

export interface ScanResult {
  status: "present" | "duplicate" | "unknown" | "error";
  message: string;
  student: Student | null;
  date: string;
  time: string | null;
}

export interface TenantInfo {
  name: string;
  academicYear: string;
  activeFile: string;
}

export interface MeInfo {
  name: string;
  initials: string;
  role: "admin" | "teacher" | "parent" | "student";
}

export type AbsenceStatus = "requested" | "approved" | "denied" | "expired";
export type AbsenceReason = "illness" | "family" | "sport" | "religious" | "other";

export interface AbsenceEvent {
  EventID: string;
  AbsenceID: string;
  At: string;
  ActorID: string;
  ActorName: string;
  Kind: "created" | "status_changed" | "note_added";
  Payload: Record<string, unknown> | string;
}

export interface Absence {
  AbsenceID: string;
  StudentID: string;
  StartDate: string;
  EndDate: string;
  Status: AbsenceStatus;
  ReasonCode: AbsenceReason;
  ReasonText: string;
  CreatedAt: string;
  CreatedBy: string;
  DecidedAt: string;
  DecidedBy: string;
  events?: AbsenceEvent[];
}

export interface DashboardSummary {
  kpis: {
    present: { value: number; ratio: number };
    absent:  { value: number };
    late:    { value: number };
    atRisk:  { value: number; hint: string };
  };
  totalStudents: number;
  year: string;
  date: string;
}

export class ApiError extends Error {
  constructor(public code: string, message: string, public status: number) {
    super(message);
    this.name = "ApiError";
  }
}

// --- CSRF bootstrap --------------------------------------------------------

let cachedCsrf: string | null = null;

/**
 * Get a CSRF token, fetching once per page-load. We intentionally
 * hold it in module memory (not localStorage) so an XSS bug can't
 * lift it from disk; the session cookie is HttpOnly so it can't be
 * lifted either, which is the second half of the protection.
 *
 * Pass `force=true` to invalidate the cache and fetch fresh — the
 * backend rotates the CSRF token after login + logout, so cached
 * tokens are stale on the very next POST.
 */
export async function getCsrfToken(force = false): Promise<string> {
  if (!force && cachedCsrf) return cachedCsrf;
  cachedCsrf = null;
  const data = await rawGet<{ token: string }>("/csrf");
  cachedCsrf = data.token;
  return cachedCsrf;
}

/** Drop the cached token. Call after server-side rotation events. */
export function clearCsrfCache() {
  cachedCsrf = null;
}

// --- HTTP helpers ----------------------------------------------------------

async function handle<T>(r: Response): Promise<T> {
  if (r.ok) return (await r.json()) as T;
  let code = "http_error";
  let message = `${r.status} ${r.statusText}`;
  try {
    const body = await r.json();
    if (body?.error?.code)    code = body.error.code;
    if (body?.error?.message) message = body.error.message;
  } catch {
    /* response wasn't JSON; keep generic message */
  }
  throw new ApiError(code, message, r.status);
}

async function rawGet<T>(path: string): Promise<T> {
  const r = await fetch(`/api/v1${path}`, {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
  });
  return handle<T>(r);
}

async function rawPatch<T>(path: string, body: unknown): Promise<T> {
  return rawWrite<T>("PATCH", path, body);
}

async function rawPost<T>(path: string, body: unknown): Promise<T> {
  return rawWrite<T>("POST", path, body);
}

async function rawDelete<T>(path: string): Promise<T> {
  return rawWrite<T>("DELETE", path, {});
}

async function rawWrite<T>(
  method: "POST" | "PATCH" | "PUT" | "DELETE",
  path: string,
  body: unknown,
): Promise<T> {
  let csrf = await getCsrfToken();
  const doFetch = (token: string) =>
    fetch(`/api/v1${path}`, {
      method,
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        "X-CSRF-Token": token,
      },
      body: JSON.stringify(body),
    });
  let r = await doFetch(csrf);
  // Server rotates the CSRF token after login/logout. If the cached
  // token is stale, refresh once and retry — exactly once.
  if (r.status === 403) {
    let stale = false;
    try {
      const peek = await r.clone().json();
      stale = peek?.error?.code === "csrf_failed";
    } catch { /* not json */ }
    if (stale) {
      csrf = await getCsrfToken(true);
      r = await doFetch(csrf);
    }
  }
  return handle<T>(r);
}

// --- Public API surface ----------------------------------------------------

export const api = {
  csrf:      ()           => rawGet<{ token: string }>("/csrf"),
  tenant:    ()           => rawGet<TenantInfo>("/tenant"),
  me:        ()           => rawGet<MeInfo>("/me"),
  dashboard: ()           => rawGet<DashboardSummary>("/dashboard"),

  students: {
    list:    ()           => rawGet<{ rows: Student[] }>("/students"),
    get:     (id: string) => rawGet<Student>(`/students/${encodeURIComponent(id)}`),
  },

  attendance: {
    today:   ()           => rawGet<{ rows: AttendanceRow[]; date: string }>("/attendance/today"),
    scan:    (studentId: string) =>
      rawPost<ScanResult>("/attendance/scan", { StudentID: studentId }),
  },

  years: {
    list:    ()           => rawGet<{ years: Array<{
      filename: string;
      year_name: string | null;
      is_active: boolean;
      is_legacy: boolean;
    }> }>("/years"),
    switch:  (filename: string) =>
      rawPost<{ ok: boolean; active: string }>("/years/switch", { filename }),
  },

  parent: {
    me: () =>
      rawGet<{
        children: Array<Student & {
          todayStatus: "Present" | "Absent" | "Late" | "Excused" | null;
          todayTime: string | null;
        }>;
        openCases: Absence[];
        date: string;
      }>("/parent/me"),
    history: () =>
      rawGet<{
        rows: Array<AttendanceRow & { StudentName: string }>;
        children: Student[];
      }>("/parent/history"),
    leave: (body: {
      StudentID: string;
      start_date: string;
      end_date?: string;
      reason_code: AbsenceReason;
      reason_text?: string;
    }) => rawPost<Absence>("/parent/leave", body),
  },

  reports: {
    attendance: (filters: {
      start?: string;
      end?: string;
      class?: string;
      student_id?: string;
      enrollment?: string;
    }) => {
      const qs = new URLSearchParams();
      for (const [k, v] of Object.entries(filters)) {
        if (v) qs.set(k, String(v));
      }
      const tail = qs.toString();
      return rawGet<{
        rows: AttendanceRow[];
        summary: {
          total: number;
          unique_students: number;
          unique_classes: number;
          unique_dates: number;
        };
        truncated: boolean;
        classes: string[];
        filters: Record<string, string | null>;
      }>(`/reports/attendance${tail ? "?" + tail : ""}`);
    },
    birthdays: (month?: number) => {
      const qs = month ? `?month=${month}` : "";
      return rawGet<{
        month: number;
        rows: Array<Student & { Age: number | null }>;
      }>(`/reports/birthdays${qs}`);
    },
  },

  auth: {
    changePassword: (current: string, next: string) =>
      rawPost<{ ok: boolean }>("/auth/change-password",
        { current, new: next }),
  },

  // ── Calendar (v3.5) ────────────────────────────────────────────────
  //
  // Working-day rules + holidays. The snapshot returned by `get` is
  // small (≤ 365 entries per year typically), so we always fetch the
  // full set and let the UI filter — keeps the month-grid render
  // cheap and synchronous.
  calendar: {
    get: (range?: { start?: string; end?: string }) => {
      const qs = new URLSearchParams();
      if (range?.start) qs.set("start", range.start);
      if (range?.end)   qs.set("end",   range.end);
      const tail = qs.toString();
      return rawGet<{
        workingDays:   string[];     // ["Mon","Tue",...]
        weekdayLabels: string[];     // full canonical list (Mon-first)
        entries: Array<{
          date:      string;          // YYYY-MM-DD
          kind:      "holiday" | "working";
          label:     string;
          createdAt: string;
          createdBy: string;
        }>;
      }>(`/calendar${tail ? "?" + tail : ""}`);
    },
    today: () =>
      rawGet<{
        date:    string;
        weekday: string;
        working: boolean;
        reason:  string;
        label:   string;
      }>("/calendar/today"),
    addHoliday: (body: { date: string; label?: string }) =>
      rawPost<{
        date: string; kind: string; label: string;
        createdAt: string; createdBy: string;
      }>("/calendar/holidays", body),
    addOverride: (body: { date: string; label?: string }) =>
      rawPost<{
        date: string; kind: string; label: string;
        createdAt: string; createdBy: string;
      }>("/calendar/overrides", body),
    removeEntry: (date: string) =>
      rawDelete<{ ok: boolean; removed: boolean }>(
        `/calendar/entries/${encodeURIComponent(date)}`,
      ),
    setWorkingDays: (days: string[]) =>
      rawWrite<{ ok: boolean; workingDays: string[] }>(
        "PATCH",
        "/calendar/working-days",
        { days },
      ),
  },

  settings: {
    /** Full Settings-sheet snapshot the admin can edit. */
    get: () => rawGet<{
      schoolName: string;
      schoolAddress: string;
      principalName: string;
      schoolPhone: string;
      academicYear: string;
    }>("/settings"),
    /** Partial update — only the keys you pass are written. */
    update: (patch: Partial<{
      schoolName: string;
      schoolAddress: string;
      principalName: string;
      schoolPhone: string;
    }>) => rawWrite<{ ok: boolean; updated: string[] }>("PATCH", "/settings", patch),
  },

  branding: {
    /** Upload a logo from the browser. Bypasses rawWrite because the
     *  payload is a File, not JSON. */
    uploadLogo: async (file: File): Promise<{ ok: boolean; filename: string; size: number }> => {
      const csrf = await getCsrfToken();
      const fd = new FormData();
      fd.append("file", file);
      const r = await fetch("/api/v1/branding/logo", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf, Accept: "application/json" },
        body: fd,
      });
      return handle(r);
    },
    clearLogo: () => rawDelete<{ ok: boolean; removed: boolean }>("/branding/logo"),

    /** Upload the hero / login-page backdrop. Raster only (png/jpg/webp). */
    uploadHero: async (file: File): Promise<{ ok: boolean; filename: string; size: number }> => {
      const csrf = await getCsrfToken();
      const fd = new FormData();
      fd.append("file", file);
      const r = await fetch("/api/v1/branding/hero", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf, Accept: "application/json" },
        body: fd,
      });
      return handle(r);
    },
    clearHero: () => rawDelete<{ ok: boolean; removed: boolean }>("/branding/hero"),
  },

  // ── ID-card pipeline (v3.7) ────────────────────────────────────────
  idcards: {
    /** Per-side template install status (filename, dimensions, size). */
    status: () => rawGet<Record<"front" | "back", {
      installed: boolean;
      filename?:   string;
      size_bytes?: number;
      width?:      number;
      height?:     number;
      url_path?:   string;
    }>>("/idcards/templates"),

    /** Upload a PNG/JPG template for `side` ("front" or "back"). */
    uploadTemplate: async (
      side: "front" | "back",
      file: File,
    ): Promise<{ ok: boolean; side: string; status: unknown }> => {
      const csrf = await getCsrfToken();
      const fd = new FormData();
      fd.append("side", side);
      fd.append("file", file);
      const r = await fetch("/api/v1/idcards/templates", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf, Accept: "application/json" },
        body: fd,
      });
      return handle(r);
    },

    deleteTemplate: (side: "front" | "back") =>
      rawDelete<{ ok: boolean; removed: boolean; status: unknown }>(
        `/idcards/templates/${encodeURIComponent(side)}`,
      ),

    /**
     * Stable URLs the browser hits with <img src> / <a download>.
     * Versioned via the optional `v` parameter so re-uploading a
     * template busts the <img> cache without a hard refresh.
     */
    frontUrl: (studentId: string, v?: string | number) =>
      `/api/v1/idcards/${encodeURIComponent(studentId)}/front.png${v ? `?v=${v}` : ""}`,
    backUrl: (studentId: string, v?: string | number) =>
      `/api/v1/idcards/${encodeURIComponent(studentId)}/back.png${v ? `?v=${v}` : ""}`,
    pdfUrl: (studentId: string) =>
      `/api/v1/idcards/${encodeURIComponent(studentId)}.pdf`,
  },

  users: {
    list:   () => rawGet<{ users: Array<{
      id: string; email: string; name: string; initials: string;
      role: "admin" | "teacher" | "parent" | "student";
      must_change_password: boolean;
    }> }>("/users"),
    create: (body: { email: string; name?: string; password: string; role: string }) =>
      rawPost<{ user: { id: string; email: string; name: string; role: string } }>("/users", body),
    /**
     * Admin-only password change for any user (including other admins).
     * Pass `forceChange: true` to flag the account so it is required to
     * pick a new password on next login — useful when handing out
     * temporary credentials.
     */
    resetPassword: (
      userId: string,
      newPassword: string,
      forceChange: boolean = false,
    ) =>
      rawPost<{ ok: boolean; force_change: boolean }>(
        `/users/${encodeURIComponent(userId)}/reset-password`,
        {
          new_password:              newPassword,
          force_change_on_next_login: forceChange,
        },
      ),
    delete: (userId: string) =>
      rawDelete<{ ok: boolean }>(`/users/${encodeURIComponent(userId)}`),
  },

  absences: {
    list: (filters?: { status?: AbsenceStatus; studentId?: string }) => {
      const qs = new URLSearchParams();
      if (filters?.status)    qs.set("status",     filters.status);
      if (filters?.studentId) qs.set("student_id", filters.studentId);
      const tail = qs.toString();
      return rawGet<{ rows: Absence[] }>(`/absences${tail ? "?" + tail : ""}`);
    },
    get: (id: string) =>
      rawGet<Absence>(`/absences/${encodeURIComponent(id)}`),
    create: (body: {
      StudentID: string;
      start_date: string;
      end_date?: string;
      reason_code: AbsenceReason;
      reason_text?: string;
      status?: AbsenceStatus;
    }) => rawPost<Absence>("/absences", body),
    transition: (id: string, status: AbsenceStatus, note?: string) =>
      rawPatch<Absence>(`/absences/${encodeURIComponent(id)}`,
        { status, note }),
    addNote: (id: string, text: string) =>
      rawPost<Absence>(`/absences/${encodeURIComponent(id)}/notes`,
        { text }),
  },
};
