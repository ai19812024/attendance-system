"use client";

import Link from "next/link";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { useParentMe } from "@/lib/hooks";
import type { AbsenceStatus } from "@/lib/api";

const TODAY_TONE = {
  Present:  "present" as const,
  Late:     "late"    as const,
  Absent:   "absent"  as const,
  Excused:  "excused" as const,
} as const;

const CASE_LABEL: Record<AbsenceStatus, string> = {
  requested: "Pending",
  approved:  "Approved",
  denied:    "Denied",
  expired:   "Expired",
};

export default function ParentHome() {
  const { data, isLoading, error } = useParentMe();

  if (isLoading) {
    return <p className="text-meta text-text-3">Loading…</p>;
  }
  if (error) {
    return (
      <div className="px-3 py-2 rounded-sm bg-danger-50 text-danger-500 text-meta font-medium">
        {error instanceof Error ? error.message : String(error)}
      </div>
    );
  }
  if (!data || data.children.length === 0) {
    return (
      <Card>
        <CardBody>
          <h2 className="text-h2 m-0 mb-2">No children linked yet</h2>
          <p className="text-meta text-text-3 m-0">
            Ask the school office to link your email to your child's
            record. Your email on file with the school must match the
            one you signed in with.
          </p>
        </CardBody>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <h1 className="text-h1 m-0">Today</h1>
      {data.children.map((c) => {
        const initials = c.Name.split(" ")
          .map((p) => p[0])
          .slice(0, 2)
          .join("")
          .toUpperCase();
        return (
          <Card key={c.StudentID}>
            <CardBody>
              <div className="flex items-center gap-3">
                <Avatar initials={initials} size="lg" />
                <div className="min-w-0 flex-1">
                  <div className="text-h2 m-0 truncate">{c.Name}</div>
                  <div className="text-meta text-text-3">
                    Class {c.Class || "—"}
                  </div>
                </div>
                {c.todayStatus ? (
                  <Badge tone={TODAY_TONE[c.todayStatus]} showDot>
                    {c.todayStatus}
                    {c.todayTime ? (
                      <> · <span className="mono tabular">{c.todayTime}</span></>
                    ) : null}
                  </Badge>
                ) : (
                  <Badge tone="neutral">Not marked yet</Badge>
                )}
              </div>

              <div className="mt-4 grid grid-cols-2 gap-2">
                <Link href={`/parent/leave?student=${c.StudentID}`}>
                  <Button variant="primary" className="w-full justify-center">
                    Request leave
                  </Button>
                </Link>
                <Link href="/parent/qr">
                  <Button variant="secondary" className="w-full justify-center">
                    Show QR
                  </Button>
                </Link>
              </div>
            </CardBody>
          </Card>
        );
      })}

      {data.openCases.length > 0 && (
        <div>
          <h2 className="text-h3 m-0 mt-6 mb-2 text-text-2 uppercase tracking-[0.05em]">
            Open absence cases
          </h2>
          <ul className="space-y-2 m-0 p-0 list-none">
            {data.openCases.map((c) => (
              <li key={c.AbsenceID}>
                <Card>
                  <CardBody className="p-3">
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-[13px] font-medium truncate">
                          Case #{c.AbsenceID.slice(4, 10)}
                        </div>
                        <div className="text-[12px] text-text-3 truncate">
                          {c.StartDate}
                          {c.EndDate ? <> – {c.EndDate}</> : <> (open)</>}{" "}
                          · {c.ReasonCode}
                        </div>
                      </div>
                      <Badge
                        tone={
                          c.Status === "approved"
                            ? "approved"
                            : c.Status === "requested"
                            ? "pending"
                            : "neutral"
                        }
                        showDot
                      >
                        {CASE_LABEL[c.Status]}
                      </Badge>
                    </div>
                  </CardBody>
                </Card>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
