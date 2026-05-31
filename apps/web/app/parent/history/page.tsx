"use client";

import { useMemo } from "react";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody } from "@/components/ui/card";
import { useParentHistory } from "@/lib/hooks";
import type { AttendanceRow } from "@/lib/api";

type Row = AttendanceRow & { StudentName: string };

const TONE = {
  Present:  "present" as const,
  Late:     "late"    as const,
  Absent:   "absent"  as const,
  Excused:  "excused" as const,
};

export default function ParentHistoryPage() {
  const { data, isLoading, error } = useParentHistory();

  const grouped = useMemo(() => {
    const map = new Map<string, Row[]>();
    for (const r of (data?.rows ?? []) as Row[]) {
      const k = r.Date;
      if (!map.has(k)) map.set(k, []);
      map.get(k)!.push(r);
    }
    return Array.from(map.entries());
  }, [data]);

  if (isLoading) return <p className="text-meta text-text-3">Loading…</p>;
  if (error) {
    return (
      <div className="px-3 py-2 rounded-sm bg-danger-50 text-danger-500 text-meta font-medium">
        {error instanceof Error ? error.message : String(error)}
      </div>
    );
  }
  if (!data || grouped.length === 0) {
    return (
      <Card>
        <CardBody>
          <p className="text-meta text-text-3 m-0">
            No attendance recorded in the last 60 days.
          </p>
        </CardBody>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <h1 className="text-h1 m-0">Attendance history</h1>
      <p className="text-meta text-text-3 m-0">
        Last 60 days for your linked children.
      </p>

      <div className="space-y-3">
        {grouped.map(([day, rows]) => (
          <Card key={day}>
            <CardBody className="p-4">
              <div className="text-[12px] uppercase tracking-[0.05em] text-text-3 font-medium mb-2 tabular">
                {day}
              </div>
              <ul className="m-0 p-0 list-none space-y-2">
                {rows.map((r) => (
                  <li
                    key={r.StudentID + r.Time}
                    className="flex items-center gap-3"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="text-[13px] font-medium truncate">
                        {r.StudentName || r.Name}
                      </div>
                      <div className="text-[12px] text-text-3 tabular">
                        {r.Time}
                      </div>
                    </div>
                    <Badge tone={TONE[r.Status]} showDot>
                      {r.Status}
                    </Badge>
                  </li>
                ))}
              </ul>
            </CardBody>
          </Card>
        ))}
      </div>
    </div>
  );
}
