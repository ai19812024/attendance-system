"use client";

import { useMemo, useState, type FormEvent } from "react";
import { Plus, X } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/ui/card";
import {
  ApiError,
  type AbsenceEvent,
  type AbsenceReason,
  type AbsenceStatus,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  useAbsence,
  useAbsenceList,
  useAddAbsenceNote,
  useCreateAbsence,
  useTransitionAbsence,
} from "@/lib/hooks";
import { cn } from "@/lib/cn";

const REASON_LABEL: Record<AbsenceReason, string> = {
  illness:   "Illness",
  family:    "Family",
  sport:     "Sport",
  religious: "Religious",
  other:     "Other",
};

const STATUS_LABEL: Record<AbsenceStatus, string> = {
  requested: "Pending",
  approved:  "Approved",
  denied:    "Denied",
  expired:   "Expired",
};

const STATUS_TONE: Record<AbsenceStatus, "pending" | "approved" | "absent" | "neutral"> = {
  requested: "pending",
  approved:  "approved",
  denied:    "absent",
  expired:   "neutral",
};

const FILTER_OPTS: ReadonlyArray<{ value: AbsenceStatus | "all"; label: string }> = [
  { value: "all",       label: "All" },
  { value: "requested", label: "Pending" },
  { value: "approved",  label: "Approved" },
  { value: "denied",    label: "Denied" },
];

export default function AbsencesPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";

  const [filter, setFilter] = useState<AbsenceStatus | "all">("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);

  const list = useAbsenceList(filter === "all" ? undefined : { status: filter });
  const rows = list.data?.rows ?? null;
  const error =
    list.error instanceof ApiError ? list.error.message :
    list.error instanceof Error    ? list.error.message :
    null;

  const counts = useMemo(() => {
    const total = rows?.length ?? 0;
    const pending = rows?.filter((r) => r.Status === "requested").length ?? 0;
    return { total, pending };
  }, [rows]);

  return (
    <div>
      <div className="flex items-end justify-between mb-6">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">
            Absences
          </h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            {counts.total} case(s) · {counts.pending} pending decision
          </p>
        </div>
        <Button variant="primary" onClick={() => setShowCreate(true)}>
          <Plus className="h-3.5 w-3.5" />
          New case
        </Button>
      </div>

      {/* Filter chips */}
      <div className="flex gap-2 mb-5 flex-wrap">
        {FILTER_OPTS.map((opt) => (
          <button
            key={opt.value}
            type="button"
            onClick={() => setFilter(opt.value)}
            className={cn(
              "px-3 py-1.5 rounded-full text-[12px] font-medium",
              "border transition-colors duration-fast ease-out",
              filter === opt.value
                ? "bg-text-1 border-text-1 text-white"
                : "bg-surface border-border text-text-2 hover:border-border-strong",
            )}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="mb-4 px-3 py-2 rounded-sm bg-danger-50 text-danger-500 text-meta font-medium">
          {error}
        </div>
      )}

      {/* List */}
      <Card>
        <CardHeader>
          <CardTitle>Recent cases</CardTitle>
        </CardHeader>
        <CardBody className="pt-2">
          {rows === null ? (
            <div className="py-8 text-center text-meta text-text-3">
              Loading…
            </div>
          ) : rows.length === 0 ? (
            <div className="py-8 text-center text-meta text-text-3">
              No cases for this filter.
            </div>
          ) : (
            <ul className="m-0 p-0 list-none">
              {rows.map((r) => (
                <li
                  key={r.AbsenceID}
                  onClick={() => setOpenId(r.AbsenceID)}
                  className="flex items-center gap-3 py-3 border-b border-border last:border-b-0 cursor-pointer hover:bg-surface-2 -mx-5 px-5 transition-colors duration-fast ease-out"
                >
                  <Avatar initials={r.StudentID.slice(0, 2).toUpperCase()} />
                  <div className="min-w-0 flex-1">
                    <div className="text-[13px] font-medium truncate">
                      Case #{r.AbsenceID.slice(4, 10)} ·{" "}
                      <code className="mono text-text-2">{r.StudentID}</code>
                    </div>
                    <div className="text-[12px] text-text-3 truncate">
                      {REASON_LABEL[r.ReasonCode]} ·{" "}
                      {r.StartDate}
                      {r.EndDate ? <> – {r.EndDate}</> : <> (open)</>}
                    </div>
                  </div>
                  <Badge tone={STATUS_TONE[r.Status]} showDot>
                    {STATUS_LABEL[r.Status]}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      {/* Detail drawer */}
      {openId && (
        <CaseDrawer
          absenceId={openId}
          onClose={() => setOpenId(null)}
          isAdmin={isAdmin}
        />
      )}

      {/* Create modal */}
      {showCreate && (
        <CreateModal
          onClose={() => setShowCreate(false)}
          onCreated={() => setShowCreate(false)}
          isAdmin={isAdmin}
        />
      )}
    </div>
  );
}

// ============================================================================
// Detail drawer
// ============================================================================

interface DrawerProps {
  absenceId: string;
  onClose: () => void;
  isAdmin: boolean;
}

function CaseDrawer({ absenceId, onClose, isAdmin }: DrawerProps) {
  const detail     = useAbsence(absenceId);
  const transition = useTransitionAbsence(absenceId);
  const addNote    = useAddAbsenceNote(absenceId);
  const [note, setNote] = useState("");

  const item = detail.data ?? null;
  const busy = transition.isPending || addNote.isPending;

  const error =
    detail.error    instanceof ApiError ? detail.error.message :
    transition.error instanceof ApiError ? transition.error.message :
    addNote.error   instanceof ApiError ? addNote.error.message :
    detail.error    instanceof Error    ? detail.error.message :
    transition.error instanceof Error   ? transition.error.message :
    addNote.error   instanceof Error    ? addNote.error.message :
    null;

  return (
    <div
      className="fixed inset-0 z-30"
      role="dialog"
      aria-modal="true"
      aria-labelledby="drawer-title"
    >
      <div
        className="absolute inset-0 bg-text-1/30 backdrop-blur-[1px]"
        onClick={onClose}
        aria-hidden
      />
      <aside className="absolute right-0 top-0 h-full w-full sm:w-[440px] bg-surface border-l border-border shadow-e3 flex flex-col motion-safe:animate-in motion-safe:slide-in-from-right motion-safe:duration-base">
        <div className="flex items-start justify-between px-5 py-4 border-b border-border">
          <div>
            <div className="text-[11px] uppercase tracking-[0.06em] text-text-3 font-medium">
              Case #{absenceId.slice(4, 10)}
            </div>
            <h2 id="drawer-title" className="text-h2 m-0 mt-0.5">
              {item ? `Student ${item.StudentID}` : "Loading…"}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="h-8 w-8 grid place-items-center rounded-sm text-text-2 hover:bg-surface-2 transition-colors duration-fast ease-out"
            aria-label="Close drawer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">
          {error && (
            <div className="px-3 py-2 rounded-sm bg-danger-50 text-danger-500 text-meta font-medium">
              {error}
            </div>
          )}

          {item && (
            <>
              <div className="space-y-2">
                <Badge tone={STATUS_TONE[item.Status]} showDot>
                  {STATUS_LABEL[item.Status]}
                </Badge>
                <dl className="grid grid-cols-[120px_1fr] gap-y-1.5 text-meta">
                  <dt className="text-text-3">Reason</dt>
                  <dd>{REASON_LABEL[item.ReasonCode]}</dd>
                  <dt className="text-text-3">Dates</dt>
                  <dd className="tabular">
                    {item.StartDate}
                    {item.EndDate ? <> – {item.EndDate}</> : <> (open-ended)</>}
                  </dd>
                  <dt className="text-text-3">Created</dt>
                  <dd className="tabular">{formatDateTime(item.CreatedAt)}</dd>
                  {item.DecidedAt && (
                    <>
                      <dt className="text-text-3">Decided</dt>
                      <dd className="tabular">{formatDateTime(item.DecidedAt)}</dd>
                    </>
                  )}
                </dl>
                {item.ReasonText && (
                  <div className="bg-surface-2 border border-border rounded-md p-3 text-body whitespace-pre-line">
                    {item.ReasonText}
                  </div>
                )}
              </div>

              {/* Timeline */}
              <div>
                <h3 className="text-h3 text-text-1 mb-2">Timeline</h3>
                <ol className="space-y-3 m-0 p-0 list-none">
                  {(item.events ?? []).map((ev) => (
                    <li key={ev.EventID} className="flex gap-3">
                      <div className="mt-1.5 h-2 w-2 rounded-full bg-brand-500 shrink-0" />
                      <div className="min-w-0 flex-1">
                        <div className="text-[13px] font-medium">
                          {renderEvent(ev)}
                        </div>
                        <div className="text-[11px] text-text-3 tabular">
                          {ev.ActorName || ev.ActorID || "system"}
                          {" · "}
                          {formatDateTime(ev.At)}
                        </div>
                      </div>
                    </li>
                  ))}
                </ol>
              </div>

              {/* Note add */}
              <form
                onSubmit={async (e: FormEvent) => {
                  e.preventDefault();
                  if (!note.trim()) return;
                  try {
                    await addNote.mutateAsync(note);
                    setNote("");
                  } catch {
                    /* surfaced via `error` above */
                  }
                }}
                className="space-y-2"
              >
                <label className="text-[12px] font-medium text-text-2">
                  Add a note
                </label>
                <textarea
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  rows={3}
                  maxLength={1000}
                  className="
                    w-full px-3 py-2 rounded-md
                    bg-surface border border-border
                    text-body text-text-1
                    focus:outline-none focus:border-brand-500
                  "
                  placeholder="Internal note — visible to staff only"
                />
                <Button
                  type="submit"
                  variant="secondary"
                  size="sm"
                  disabled={busy || !note.trim()}
                >
                  Post note
                </Button>
              </form>
            </>
          )}
        </div>

        {item && (
          <div className="border-t border-border px-5 py-3 flex gap-2 flex-wrap">
            {item.Status === "requested" && isAdmin && (
              <>
                <Button
                  variant="primary"
                  size="sm"
                  disabled={busy}
                  onClick={() => transition.mutate({ status: "approved" })}
                >
                  Approve
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  disabled={busy}
                  onClick={() => transition.mutate({ status: "denied" })}
                >
                  Deny
                </Button>
              </>
            )}
            {item.Status === "approved" && isAdmin && (
              <Button
                variant="secondary"
                size="sm"
                disabled={busy}
                onClick={() => transition.mutate({ status: "expired" })}
              >
                Mark expired
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={onClose}>
              Close
            </Button>
          </div>
        )}
      </aside>
    </div>
  );
}

function renderEvent(ev: AbsenceEvent): string {
  const p = (typeof ev.Payload === "string" ? {} : ev.Payload) as Record<
    string,
    unknown
  >;
  switch (ev.Kind) {
    case "created":
      return `Case created (${(p.status as string) || "requested"})`;
    case "status_changed":
      return `Status changed: ${(p.from as string) ?? "?"} → ${
        (p.to as string) ?? "?"
      }${p.note ? ` · "${(p.note as string).slice(0, 80)}"` : ""}`;
    case "note_added":
      return (p.text as string) || "(empty note)";
    default:
      return ev.Kind;
  }
}

function formatDateTime(iso: string): string {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    return d.toLocaleString();
  } catch {
    return iso;
  }
}

// ============================================================================
// Create modal
// ============================================================================

interface CreateModalProps {
  onClose: () => void;
  onCreated: () => void;
  isAdmin: boolean;
}

function CreateModal({ onClose, onCreated, isAdmin }: CreateModalProps) {
  const [studentId, setStudentId] = useState("");
  const [start, setStart] = useState(new Date().toISOString().slice(0, 10));
  const [end, setEnd] = useState("");
  const [reason, setReason] = useState<AbsenceReason>("illness");
  const [text, setText] = useState("");
  const [preApprove, setPreApprove] = useState(false);
  const createMutation = useCreateAbsence();

  const busy = createMutation.isPending;
  const error =
    createMutation.error instanceof ApiError ? createMutation.error.message :
    createMutation.error instanceof Error    ? createMutation.error.message :
    null;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    try {
      await createMutation.mutateAsync({
        StudentID:   studentId.trim(),
        start_date:  start,
        end_date:    end || undefined,
        reason_code: reason,
        reason_text: text,
        status:      isAdmin && preApprove ? "approved" : "requested",
      });
      onCreated();
    } catch {
      /* surfaced via `error` above */
    }
  }

  return (
    <div className="fixed inset-0 z-40 grid place-items-center p-4" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-text-1/30" onClick={onClose} aria-hidden />
      <form
        onSubmit={onSubmit}
        className="relative w-full max-w-md bg-surface border border-border rounded-lg shadow-e3 motion-safe:animate-in motion-safe:fade-in motion-safe:duration-base"
      >
        <div className="px-5 py-4 border-b border-border flex items-center justify-between">
          <h2 className="text-h2 m-0">New absence case</h2>
          <button
            type="button"
            onClick={onClose}
            className="h-8 w-8 grid place-items-center rounded-sm text-text-2 hover:bg-surface-2"
            aria-label="Close"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="px-5 py-4 space-y-3">
          <div>
            <label className="text-[12px] font-medium text-text-2 mb-1 block">
              Student ID
            </label>
            <input
              value={studentId}
              onChange={(e) => setStudentId(e.target.value)}
              required
              maxLength={32}
              pattern="[A-Za-z0-9_\-]{1,32}"
              className="w-full px-3 py-2 rounded-md bg-surface border border-border text-body focus:outline-none focus:border-brand-500 font-mono"
              placeholder="e.g. S0014"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[12px] font-medium text-text-2 mb-1 block">
                Start date
              </label>
              <input
                type="date"
                value={start}
                onChange={(e) => setStart(e.target.value)}
                required
                className="w-full px-3 py-2 rounded-md bg-surface border border-border text-body focus:outline-none focus:border-brand-500"
              />
            </div>
            <div>
              <label className="text-[12px] font-medium text-text-2 mb-1 block">
                End date <span className="text-text-3">(optional)</span>
              </label>
              <input
                type="date"
                value={end}
                onChange={(e) => setEnd(e.target.value)}
                min={start}
                className="w-full px-3 py-2 rounded-md bg-surface border border-border text-body focus:outline-none focus:border-brand-500"
              />
            </div>
          </div>
          <div>
            <label className="text-[12px] font-medium text-text-2 mb-1 block">
              Reason
            </label>
            <div className="flex flex-wrap gap-1.5">
              {(Object.keys(REASON_LABEL) as AbsenceReason[]).map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setReason(r)}
                  className={cn(
                    "px-3 py-1.5 rounded-full text-[12px] font-medium border transition-colors duration-fast ease-out",
                    reason === r
                      ? "bg-brand-50 border-brand-100 text-brand-700"
                      : "bg-surface border-border text-text-2 hover:border-border-strong",
                  )}
                >
                  {REASON_LABEL[r]}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="text-[12px] font-medium text-text-2 mb-1 block">
              Notes <span className="text-text-3">(optional, max 500)</span>
            </label>
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={3}
              maxLength={500}
              className="w-full px-3 py-2 rounded-md bg-surface border border-border text-body focus:outline-none focus:border-brand-500"
              placeholder="Parent's explanation, supporting context…"
            />
          </div>
          {isAdmin && (
            <label className="flex items-center gap-2 text-meta text-text-2">
              <input
                type="checkbox"
                checked={preApprove}
                onChange={(e) => setPreApprove(e.target.checked)}
              />
              Pre-approve (admin only)
            </label>
          )}

          {error && (
            <div className="px-3 py-2 rounded-sm bg-danger-50 text-danger-500 text-meta font-medium">
              {error}
            </div>
          )}
        </div>

        <div className="px-5 py-3 border-t border-border flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "Saving…" : "Create case"}
          </Button>
        </div>
      </form>
    </div>
  );
}
