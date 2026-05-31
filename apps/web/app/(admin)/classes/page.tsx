"use client";

import Link from "next/link";
import { Users2 } from "lucide-react";
import { Card, CardBody, CardHeader, CardSub, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { useStudents } from "@/lib/hooks";

export default function ClassesPage() {
  const q = useStudents();
  const rows = q.data?.rows ?? [];

  const byClass = new Map<string, number>();
  for (const r of rows) {
    const k = r.Class || "(unassigned)";
    byClass.set(k, (byClass.get(k) ?? 0) + 1);
  }
  const classes = Array.from(byClass.entries()).sort((a, b) => a[0].localeCompare(b[0]));

  return (
    <div>
      <div className="flex items-end justify-between mb-6">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">Classes</h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            {classes.length} class(es) · {rows.length} student(s)
          </p>
        </div>
      </div>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Roster by class</CardTitle>
            <CardSub>Click a class to filter the students page.</CardSub>
          </div>
        </CardHeader>
        <CardBody className="pt-3">
          {q.isLoading ? (
            <div className="py-8 text-center text-text-3 text-meta">Loading…</div>
          ) : classes.length === 0 ? (
            <div className="py-8 text-center text-text-3 text-meta">
              <Users2 className="h-6 w-6 mx-auto mb-2" />
              No students yet.
            </div>
          ) : (
            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2">
              {classes.map(([name, count]) => (
                <Link
                  key={name}
                  href={`/students?class=${encodeURIComponent(name)}`}
                  className="flex items-center justify-between px-3 py-2 rounded-md border border-border hover:bg-surface-2"
                >
                  <span className="text-meta">{name}</span>
                  <span className="text-meta font-mono tabular text-text-3">{count}</span>
                </Link>
              ))}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
