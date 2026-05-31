"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Search, Plus, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, CardSub, CardTitle } from "@/components/ui/card";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { useStudents, useTenant } from "@/lib/hooks";
import type { Student } from "@/lib/api";

export default function StudentsListPage() {
  const tenant   = useTenant();
  const students = useStudents();
  const offline  = !!(tenant.error || students.error);

  const [query, setQuery] = useState("");
  const [classFilter, setClassFilter] = useState<string>("");

  const rows: Student[] = students.data?.rows ?? [];

  const classes = useMemo(
    () => Array.from(new Set(rows.map((r) => r.Class).filter(Boolean))).sort(),
    [rows],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return rows.filter((r) => {
      if (classFilter && r.Class !== classFilter) return false;
      if (!q) return true;
      return (
        r.StudentID.toLowerCase().includes(q) ||
        r.Name.toLowerCase().includes(q) ||
        (r.ParentName || "").toLowerCase().includes(q) ||
        (r.Phone || "").includes(q)
      );
    });
  }, [rows, query, classFilter]);

  return (
    <div>
      {offline && (
        <div className="mb-4 flex items-center gap-2 px-3 py-2 rounded-sm bg-warning-50 text-warning-500 text-meta font-medium">
          Backend at /api/v1 not reachable — showing empty list.
        </div>
      )}

      <div className="flex items-end justify-between mb-6">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">
            Students
          </h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            {filtered.length} of {rows.length} · AY {tenant.data?.academicYear || "—"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href="http://localhost:5000/admin"
            target="_blank"
            rel="noreferrer noopener"
            className="text-meta text-text-3 hover:text-text-1"
            title="The full add / edit / import forms still live in the legacy UI."
          >
            Legacy admin ↗
          </Link>
          <Button variant="primary" disabled title="Coming in v2.9">
            <Plus className="h-3.5 w-3.5" />
            Add student
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Roster</CardTitle>
            <CardSub>Filter and search — click a row for the detail view.</CardSub>
          </div>
        </CardHeader>
        <CardBody className="pt-3">
          {/* Filter bar */}
          <div className="flex flex-wrap items-center gap-2 mb-4">
            <div className="relative flex-1 min-w-[240px]">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-text-3" />
              <input
                type="text"
                placeholder="Search ID, name, parent, phone…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="
                  w-full pl-9 pr-3 py-2
                  bg-surface border border-border rounded-md
                  text-meta
                  focus:outline-none focus:border-brand-500
                "
              />
            </div>
            <select
              value={classFilter}
              onChange={(e) => setClassFilter(e.target.value)}
              className="
                px-3 py-2 bg-surface border border-border rounded-md
                text-meta focus:outline-none focus:border-brand-500
              "
            >
              <option value="">All classes</option>
              {classes.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          {/* Table */}
          {students.isLoading ? (
            <EmptyState label="Loading students…" />
          ) : filtered.length === 0 ? (
            <EmptyState
              label={rows.length === 0 ? "No students on the roster yet." : "No matches."}
            />
          ) : (
            <div className="overflow-x-auto -mx-1">
              <table className="w-full text-meta">
                <thead>
                  <tr className="text-left text-text-3 text-[11px] uppercase tracking-[0.05em] border-b border-border">
                    <th className="py-2 px-2 font-medium">ID</th>
                    <th className="py-2 px-2 font-medium">Name</th>
                    <th className="py-2 px-2 font-medium">Class</th>
                    <th className="py-2 px-2 font-medium">Parent</th>
                    <th className="py-2 px-2 font-medium">Phone</th>
                    <th className="py-2 px-2 font-medium">Age</th>
                    <th className="py-2 px-2 font-medium">Next yr.</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((s) => (
                    <tr
                      key={s.StudentID}
                      className="border-b border-border last:border-b-0 hover:bg-surface-2 transition-colors duration-fast ease-out"
                    >
                      <td className="py-2 px-2 font-mono tabular text-text-2">
                        <Link href={`/students/${encodeURIComponent(s.StudentID)}`} className="hover:underline">
                          {s.StudentID}
                        </Link>
                      </td>
                      <td className="py-2 px-2">
                        <Link href={`/students/${encodeURIComponent(s.StudentID)}`}
                          className="inline-flex items-center gap-2 hover:underline">
                          <Avatar initials={initials(s.Name)} />
                          {s.Name}
                        </Link>
                      </td>
                      <td className="py-2 px-2 text-text-2">{s.Class}</td>
                      <td className="py-2 px-2 text-text-2">{s.ParentName || "—"}</td>
                      <td className="py-2 px-2 text-text-2 tabular">{s.Phone || "—"}</td>
                      <td className="py-2 px-2 text-text-2 tabular">
                        {s.Age == null ? "—" : s.Age}
                      </td>
                      <td className="py-2 px-2">
                        {s.EnrolledNextYear === "Yes"
                          ? <Badge tone="approved">Yes</Badge>
                          : <Badge tone="pending">No</Badge>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function initials(name: string): string {
  const parts = (name || "").split(/\s+/).filter(Boolean);
  if (!parts.length) return "·";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function EmptyState({ label }: { label: string }) {
  return (
    <div className="flex flex-col items-center justify-center py-10 text-text-3">
      <Users className="h-6 w-6 mb-2" />
      <div className="text-meta">{label}</div>
    </div>
  );
}
