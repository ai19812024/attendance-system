"use client";

import { useState, useEffect } from "react";
import { Card, CardBody } from "@/components/ui/card";
import { useParentMe } from "@/lib/hooks";

export default function ParentQrPage() {
  const { data, isLoading, error } = useParentMe();
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    if (data?.children?.[0] && !selected) {
      setSelected(data.children[0].StudentID);
    }
  }, [data, selected]);

  if (isLoading) return <p className="text-meta text-text-3">Loading…</p>;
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
          <p className="text-meta text-text-3 m-0">
            No children linked yet.
          </p>
        </CardBody>
      </Card>
    );
  }

  const child = data.children.find((c) => c.StudentID === selected) ??
                data.children[0];
  // The Flask backend serves student QR PNGs from /static/qrcodes/<id>.png.
  // Same origin via the Next dev rewrite — no /api/v1 prefix.
  const qrUrl = `/static/qrcodes/${encodeURIComponent(child.StudentID)}.png`;

  return (
    <div className="space-y-4">
      <h1 className="text-h1 m-0">Student QR</h1>
      <p className="text-meta text-text-3 m-0">
        Have the school scan this at the entry. The code encodes only
        the Student ID — no personal data.
      </p>

      {data.children.length > 1 && (
        <select
          value={child.StudentID}
          onChange={(e) => setSelected(e.target.value)}
          className="w-full px-3 py-2 rounded-md bg-surface border border-border text-body focus:outline-none focus:border-brand-500"
        >
          {data.children.map((c) => (
            <option key={c.StudentID} value={c.StudentID}>
              {c.Name} · {c.Class || "—"}
            </option>
          ))}
        </select>
      )}

      <Card>
        <CardBody className="text-center py-6">
          <div className="text-[12px] uppercase tracking-[0.05em] text-text-3 font-medium mb-3">
            {child.Name}
          </div>
          <div className="inline-block p-4 bg-white rounded-md border border-border">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={qrUrl}
              alt={`QR code for ${child.Name}`}
              className="w-64 h-64 block"
            />
          </div>
          <div className="mt-3 mono tabular text-text-2">{child.StudentID}</div>
          <a
            href={qrUrl}
            download={`${child.StudentID}.png`}
            className="inline-block mt-3 text-meta text-brand-500 underline"
          >
            Download QR
          </a>
        </CardBody>
      </Card>
    </div>
  );
}
