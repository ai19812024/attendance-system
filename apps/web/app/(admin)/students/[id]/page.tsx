"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, IdCard, Mail, Phone, MapPin, User } from "lucide-react";
import { Card, CardBody, CardHeader, CardTitle, CardSub } from "@/components/ui/card";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useStudent } from "@/lib/hooks";

export default function StudentDetailPage() {
  const params = useParams<{ id: string }>();
  const id     = params?.id ? decodeURIComponent(String(params.id)) : null;
  const q      = useStudent(id);
  const s      = q.data;

  if (!id) return <div>Invalid student ID.</div>;

  if (q.isLoading) {
    return <div className="text-text-3 text-meta py-10">Loading…</div>;
  }

  if (q.error || !s) {
    return (
      <div className="py-10">
        <Link href="/students" className="text-meta text-text-3 hover:text-text-1 inline-flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to students
        </Link>
        <Card className="mt-4">
          <CardBody>
            <div className="text-danger-500 text-meta font-medium">
              {q.error ? (q.error as Error).message : `Student '${id}' not found.`}
            </div>
          </CardBody>
        </Card>
      </div>
    );
  }

  const address = [
    s.AddressLine1,
    s.AddressLine2,
    s.ApartmentNumber ? `Apt ${s.ApartmentNumber}` : "",
    [s.City, s.State, s.ZipCode].filter(Boolean).join(", "),
    s.Country,
  ].filter(Boolean).join(" · ");

  return (
    <div>
      <Link href="/students" className="text-meta text-text-3 hover:text-text-1 inline-flex items-center gap-1 mb-4">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to students
      </Link>

      <div className="flex items-start justify-between gap-4 mb-6">
        <div className="flex items-center gap-3">
          <Avatar initials={initials(s.Name)} size="lg" />
          <div>
            <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">
              {s.Name}
            </h1>
            <p className="text-meta text-text-3 m-0 mt-1">
              <span className="font-mono tabular">{s.StudentID}</span> · {s.Class}
              {s.Age != null && <> · {s.Age} yrs</>}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {s.EnrolledNextYear === "Yes"
            ? <Badge tone="approved">Enrolled next year</Badge>
            : <Badge tone="pending">Not enrolled next year</Badge>}
          <Link
            href={`http://localhost:5000/admin/edit/${encodeURIComponent(s.StudentID)}`}
            target="_blank" rel="noreferrer noopener">
            <Button variant="secondary">
              Edit in legacy UI ↗
            </Button>
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Contact</CardTitle>
              <CardSub>Parent / guardian</CardSub>
            </div>
          </CardHeader>
          <CardBody className="pt-2 space-y-2">
            <Row icon={<User className="h-3.5 w-3.5" />} label="Parent" value={s.ParentName || "—"} />
            <Row icon={<Phone className="h-3.5 w-3.5" />} label="Phone"  value={s.Phone || "—"} />
            <Row icon={<Mail  className="h-3.5 w-3.5" />} label="Email"  value={s.ParentEmail || "—"} />
            {address && (
              <Row icon={<MapPin className="h-3.5 w-3.5" />} label="Address" value={address} />
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>ID card & QR</CardTitle>
              <CardSub>Print from the legacy UI.</CardSub>
            </div>
          </CardHeader>
          <CardBody className="pt-2 space-y-3">
            <div className="flex items-center gap-3">
              <img
                src={`http://localhost:5000/static/qrcodes/${encodeURIComponent(s.StudentID)}.png`}
                alt={`QR for ${s.StudentID}`}
                className="h-24 w-24 rounded-md border border-border bg-white p-1"
                onError={(e) => { (e.target as HTMLImageElement).style.opacity = "0.2"; }}
              />
              <div className="text-meta text-text-3">
                Scan with the attendance page or print onto the ID card template.
              </div>
            </div>
            <Link
              href={`http://localhost:5000/admin/idcard/${encodeURIComponent(s.StudentID)}`}
              target="_blank" rel="noreferrer noopener">
              <Button variant="secondary" className="w-full">
                <IdCard className="h-3.5 w-3.5" />
                Open printable ID card
              </Button>
            </Link>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function initials(name: string): string {
  const parts = (name || "").split(/\s+/).filter(Boolean);
  if (!parts.length) return "·";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function Row({
  icon, label, value,
}: { icon: React.ReactNode; label: string; value: string }) {
  return (
    <div className="flex items-start gap-3 text-meta">
      <span className="text-text-3 mt-0.5">{icon}</span>
      <span className="text-text-3 w-16 shrink-0">{label}</span>
      <span className="text-text-1 break-words">{value}</span>
    </div>
  );
}
