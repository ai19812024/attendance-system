"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query";
import { api, type Absence, type AbsenceReason, type AbsenceStatus, type ScanResult } from "./api";
import { qk } from "./query-client";

// =========================================================================
// Reads — useQuery
// =========================================================================

export const useTenant = () =>
  useQuery({
    queryKey: qk.tenant(),
    queryFn: () => api.tenant(),
  });

export const useDashboard = () =>
  useQuery({
    queryKey: qk.dashboard(),
    queryFn: () => api.dashboard(),
  });

export const useTodayAttendance = () =>
  useQuery({
    queryKey: qk.todayAttendance(),
    queryFn: () => api.attendance.today(),
  });

export const useAbsenceList = (filters?: { status?: AbsenceStatus }) =>
  useQuery({
    queryKey: qk.absences(filters),
    queryFn: () => api.absences.list(filters),
  });

export const useAbsence = (id: string | null) =>
  useQuery({
    queryKey: id ? qk.absence(id) : ["absences", "detail", "_none"],
    queryFn: () => api.absences.get(id!),
    enabled: !!id,
  });

export const useYears = () =>
  useQuery({
    queryKey: qk.years(),
    queryFn: () => api.years.list(),
  });

// --- Students (v2.8) -------------------------------------------------------

export const useStudents = () =>
  useQuery({
    queryKey: qk.students(),
    queryFn: () => api.students.list(),
  });

export const useStudent = (id: string | null) =>
  useQuery({
    queryKey: id ? qk.student(id) : ["students", "detail", "_none"],
    queryFn: () => api.students.get(id!),
    enabled: !!id,
  });

// --- Reports (v2.8) --------------------------------------------------------

export const useReportAttendance = (filters: Record<string, string>) =>
  useQuery({
    queryKey: qk.reportAttendance(filters),
    queryFn: () => api.reports.attendance(filters),
    // Reports are expensive on the Excel side — give them a longer
    // stale window than the live counters.
    staleTime: 60_000,
  });

export const useReportBirthdays = (month: number) =>
  useQuery({
    queryKey: qk.reportBirthdays(month),
    queryFn: () => api.reports.birthdays(month),
    staleTime: 60_000,
  });

// --- Auth (v2.8) -----------------------------------------------------------

export function useChangePassword() {
  return useMutation<
    { ok: boolean },
    Error,
    { current: string; next: string }
  >({
    mutationFn: ({ current, next }) => api.auth.changePassword(current, next),
  });
}

// --- Calendar (v3.5) -------------------------------------------------------
//
// Holidays + working-day overrides + weekly pattern. All four
// mutations invalidate both the snapshot and the today-status hook
// so the dashboard widget stays in sync the instant an admin edits
// the calendar.

export const useCalendar = () =>
  useQuery({
    queryKey: qk.calendar(),
    queryFn:  () => api.calendar.get(),
  });

export const useCalendarToday = () =>
  useQuery({
    queryKey: qk.calendarToday(),
    queryFn:  () => api.calendar.today(),
  });

function _invalidateCalendar(qc: ReturnType<typeof useQueryClient>) {
  return Promise.all([
    qc.invalidateQueries({ queryKey: qk.calendar() }),
    qc.invalidateQueries({ queryKey: qk.calendarToday() }),
  ]);
}

export function useAddHoliday() {
  const qc = useQueryClient();
  return useMutation<
    { date: string; kind: string; label: string },
    Error,
    { date: string; label?: string }
  >({
    mutationFn: (body) => api.calendar.addHoliday(body),
    onSuccess:  () => _invalidateCalendar(qc),
  });
}

export function useAddOverride() {
  const qc = useQueryClient();
  return useMutation<
    { date: string; kind: string; label: string },
    Error,
    { date: string; label?: string }
  >({
    mutationFn: (body) => api.calendar.addOverride(body),
    onSuccess:  () => _invalidateCalendar(qc),
  });
}

export function useRemoveCalendarEntry() {
  const qc = useQueryClient();
  return useMutation<{ ok: boolean; removed: boolean }, Error, string>({
    mutationFn: (date) => api.calendar.removeEntry(date),
    onSuccess:  () => _invalidateCalendar(qc),
  });
}

export function useSetWorkingDays() {
  const qc = useQueryClient();
  return useMutation<
    { ok: boolean; workingDays: string[] },
    Error,
    string[]
  >({
    mutationFn: (days) => api.calendar.setWorkingDays(days),
    onSuccess:  () => _invalidateCalendar(qc),
  });
}

// --- Settings (v3.4) -------------------------------------------------------
//
// School-identity card on /settings. Reads the Settings sheet directly
// so the form can preload the current values, and invalidates `tenant`
// after a successful write so the sidebar + topbar reflect the new
// name without a hard refresh.

export const useSettings = () =>
  useQuery({
    queryKey: ["settings"] as const,
    queryFn: () => api.settings.get(),
  });

export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation<
    { ok: boolean; updated: string[] },
    Error,
    Partial<{
      schoolName: string;
      schoolAddress: string;
      principalName: string;
      schoolPhone: string;
    }>
  >({
    mutationFn: (patch) => api.settings.update(patch),
    onSuccess: async () => {
      // Sidebar + topbar both pull from useTenant — invalidating it
      // is what makes the school-name change appear instantly.
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["settings"] as const }),
        qc.invalidateQueries({ queryKey: qk.tenant() }),
      ]);
    },
  });
}

// --- Users (v2.9) ----------------------------------------------------------

export const useUsers = () =>
  useQuery({
    queryKey: qk.users(),
    queryFn: () => api.users.list(),
  });

export function useCreateUser() {
  const qc = useQueryClient();
  return useMutation<
    { user: { id: string; email: string; name: string; role: string } },
    Error,
    { email: string; name?: string; password: string; role: string }
  >({
    mutationFn: (body) => api.users.create(body),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: qk.users() });
    },
  });
}

export function useResetUserPassword() {
  return useMutation<
    { ok: boolean; force_change: boolean },
    Error,
    { userId: string; newPassword: string; forceChange?: boolean }
  >({
    mutationFn: ({ userId, newPassword, forceChange }) =>
      api.users.resetPassword(userId, newPassword, !!forceChange),
  });
}

export function useDeleteUser() {
  const qc = useQueryClient();
  return useMutation<{ ok: boolean }, Error, string>({
    mutationFn: (userId) => api.users.delete(userId),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: qk.users() });
    },
  });
}

// --- ID-card templates (v3.7) ---------------------------------------------
//
// The status query is the only thing we cache. Front/back image bytes
// and the printable PDF are never pulled through React Query — the UI
// just sets <img src={api.idcards.frontUrl(id, v)} /> and lets the
// browser cache them. That keeps memory predictable even when an admin
// scrolls through 500 students.

export const useIdcardTemplates = () =>
  useQuery({
    queryKey: qk.idcardTemplates(),
    queryFn: () => api.idcards.status(),
  });

export function useUploadIdcardTemplate() {
  const qc = useQueryClient();
  return useMutation<
    { ok: boolean; side: string; status: unknown },
    Error,
    { side: "front" | "back"; file: File }
  >({
    mutationFn: ({ side, file }) => api.idcards.uploadTemplate(side, file),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: qk.idcardTemplates() });
    },
  });
}

export function useDeleteIdcardTemplate() {
  const qc = useQueryClient();
  return useMutation<
    { ok: boolean; removed: boolean; status: unknown },
    Error,
    "front" | "back"
  >({
    mutationFn: (side) => api.idcards.deleteTemplate(side),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: qk.idcardTemplates() });
    },
  });
}


// --- Parent portal (v2.5) -------------------------------------------------

export const useParentMe = () =>
  useQuery({
    queryKey: qk.parentMe(),
    queryFn: () => api.parent.me(),
  });

export const useParentHistory = () =>
  useQuery({
    queryKey: qk.parentHistory(),
    queryFn: () => api.parent.history(),
  });

export function useParentLeave() {
  const qc = useQueryClient();
  return useMutation<
    Absence,
    Error,
    {
      StudentID: string;
      start_date: string;
      end_date?: string;
      reason_code: AbsenceReason;
      reason_text?: string;
    }
  >({
    mutationFn: (body) => api.parent.leave(body),
    onSuccess: async () => {
      // New open case → home + history both want to reflect it.
      await qc.invalidateQueries({ queryKey: qk.parentMe() });
      await qc.invalidateQueries({ queryKey: qk.parentHistory() });
    },
  });
}

// =========================================================================
// Mutations — useMutation
// Each mutation invalidates the query keys whose contents could have
// changed, so consuming components refetch fresh data automatically.
// =========================================================================

export function useScan(
  options?: UseMutationOptions<ScanResult, Error, string>,
) {
  const qc = useQueryClient();
  return useMutation<ScanResult, Error, string>({
    mutationFn: (studentId) => api.attendance.scan(studentId),
    ...options,
    onSuccess: async (data, vars, ctx) => {
      // Only invalidate if the server actually wrote a row.
      if (data.status === "present") {
        await Promise.all([
          qc.invalidateQueries({ queryKey: qk.todayAttendance() }),
          qc.invalidateQueries({ queryKey: qk.dashboard() }),
        ]);
      }
      options?.onSuccess?.(data, vars, ctx);
    },
  });
}

export function useCreateAbsence() {
  const qc = useQueryClient();
  return useMutation<
    Absence,
    Error,
    {
      StudentID: string;
      start_date: string;
      end_date?: string;
      reason_code: AbsenceReason;
      reason_text?: string;
      status?: AbsenceStatus;
    }
  >({
    mutationFn: (body) => api.absences.create(body),
    onSuccess: async () => {
      // Invalidate every absence-list cache key (any filter).
      await qc.invalidateQueries({
        predicate: (q) => q.queryKey[0] === "absences",
      });
    },
  });
}

export function useTransitionAbsence(absenceId: string) {
  const qc = useQueryClient();
  return useMutation<Absence, Error, { status: AbsenceStatus; note?: string }>({
    mutationFn: ({ status, note }) =>
      api.absences.transition(absenceId, status, note),
    onSuccess: async (data) => {
      // Seed the detail cache directly + invalidate lists.
      qc.setQueryData(qk.absence(absenceId), data);
      await qc.invalidateQueries({
        predicate: (q) => q.queryKey[0] === "absences" && q.queryKey[1] === "list",
      });
    },
  });
}

export function useAddAbsenceNote(absenceId: string) {
  const qc = useQueryClient();
  return useMutation<Absence, Error, string>({
    mutationFn: (text) => api.absences.addNote(absenceId, text),
    onSuccess: async (data) => {
      qc.setQueryData(qk.absence(absenceId), data);
    },
  });
}

export function useSwitchYear() {
  const qc = useQueryClient();
  return useMutation<{ ok: boolean; active: string }, Error, string>({
    mutationFn: (filename) => api.years.switch(filename),
    onSuccess: async () => {
      // Year switch invalidates basically everything year-scoped.
      await qc.invalidateQueries();
    },
  });
}
