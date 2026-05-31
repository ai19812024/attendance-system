"use client";

import { Suspense, useEffect, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import type { AbsenceReason } from "@/lib/api";
import { useParentLeave, useParentMe } from "@/lib/hooks";
import { cn } from "@/lib/cn";

const REASONS: Array<{ value: AbsenceReason; label: string }> = [
  { value: "illness",   label: "Illness" },
  { value: "family",    label: "Family" },
  { value: "sport",     label: "Sport" },
  { value: "religious", label: "Religious" },
  { value: "other",     label: "Other" },
];

export default function ParentLeavePage() {
  return (
    <Suspense fallback={<p className="text-meta text-text-3">Loading…</p>}>
      <LeaveForm />
    </Suspense>
  );
}

function LeaveForm() {
  const sp = useSearchParams();
  const router = useRouter();
  const me = useParentMe();
  const mutation = useParentLeave();

  const [studentId, setStudentId] = useState(sp.get("student") || "");
  const [start, setStart] = useState(new Date().toISOString().slice(0, 10));
  const [end, setEnd] = useState("");
  const [reason, setReason] = useState<AbsenceReason>("illness");
  const [text, setText] = useState("");
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!studentId && me.data?.children?.[0]) {
      setStudentId(me.data.children[0].StudentID);
    }
  }, [me.data, studentId]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    try {
      await mutation.mutateAsync({
        StudentID:   studentId,
        start_date:  start,
        end_date:    end || undefined,
        reason_code: reason,
        reason_text: text,
      });
      setDone(true);
      // Back to home after a short pause.
      setTimeout(() => router.replace("/parent"), 1400);
    } catch {
      /* error surfaced via mutation.error */
    }
  }

  if (done) {
    return (
      <Card>
        <CardBody className="text-center py-10">
          <div className="mx-auto mb-3 h-12 w-12 rounded-full bg-success-50 grid place-items-center">
            <Check className="h-6 w-6 text-success-500" />
          </div>
          <h2 className="text-h2 m-0">Request submitted</h2>
          <p className="text-meta text-text-3 mt-1">
            The school will review your request shortly.
          </p>
        </CardBody>
      </Card>
    );
  }

  const children = me.data?.children ?? [];
  const errorMsg =
    mutation.error instanceof Error ? mutation.error.message : null;

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <h1 className="text-h1 m-0">Request leave</h1>

      {/* Child selector — only shown if >1 child */}
      {children.length > 1 && (
        <div>
          <label className="text-[12px] font-medium text-text-2 mb-1 block">
            Child
          </label>
          <select
            value={studentId}
            onChange={(e) => setStudentId(e.target.value)}
            required
            className="w-full px-3 py-2 rounded-md bg-surface border border-border text-body focus:outline-none focus:border-brand-500"
          >
            {children.map((c) => (
              <option key={c.StudentID} value={c.StudentID}>
                {c.Name} · {c.Class || "—"}
              </option>
            ))}
          </select>
        </div>
      )}

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="text-[12px] font-medium text-text-2 mb-1 block">
            From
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
            To <span className="text-text-3">(optional)</span>
          </label>
          <input
            type="date"
            value={end}
            min={start}
            onChange={(e) => setEnd(e.target.value)}
            className="w-full px-3 py-2 rounded-md bg-surface border border-border text-body focus:outline-none focus:border-brand-500"
          />
        </div>
      </div>

      <div>
        <label className="text-[12px] font-medium text-text-2 mb-1 block">
          Reason
        </label>
        <div className="flex flex-wrap gap-1.5">
          {REASONS.map((r) => (
            <button
              key={r.value}
              type="button"
              onClick={() => setReason(r.value)}
              className={cn(
                "px-3 py-1.5 rounded-full text-[12px] font-medium border transition-colors duration-fast ease-out",
                reason === r.value
                  ? "bg-brand-50 border-brand-100 text-brand-700"
                  : "bg-surface border-border text-text-2 hover:border-border-strong",
              )}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <div>
        <label className="text-[12px] font-medium text-text-2 mb-1 block">
          Notes <span className="text-text-3">(optional)</span>
        </label>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={3}
          maxLength={500}
          className="w-full px-3 py-2 rounded-md bg-surface border border-border text-body focus:outline-none focus:border-brand-500"
          placeholder="Anything the school should know…"
        />
      </div>

      {errorMsg && (
        <div className="px-3 py-2 rounded-sm bg-danger-50 text-danger-500 text-meta font-medium">
          {errorMsg}
        </div>
      )}

      <Button
        type="submit"
        variant="primary"
        size="lg"
        className="w-full justify-center"
        disabled={mutation.isPending || !studentId}
      >
        {mutation.isPending ? "Submitting…" : "Submit request"}
      </Button>
    </form>
  );
}
