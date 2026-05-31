"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  IdCard,
  Upload,
  Trash2,
  Download,
  Printer,
  Search,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import {
  Card,
  CardBody,
  CardHeader,
  CardSub,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  useStudents,
  useIdcardTemplates,
  useUploadIdcardTemplate,
  useDeleteIdcardTemplate,
} from "@/lib/hooks";
import { api, ApiError, type Student } from "@/lib/api";

/**
 * /id-cards — end-to-end ID-card workflow.
 *
 * The legacy /admin page can still upload templates, but everything
 * the front-of-house admin needs is now consolidated here:
 *
 *   1. Two template cards (Front / Back) with a thumbnail of the
 *      currently-installed image, dimensions, file size, and an
 *      upload widget that streams a PNG/JPG through the
 *      `/api/v1/idcards/templates` endpoint.
 *
 *   2. A scrollable student picker (search-as-you-type).
 *
 *   3. Live front + back preview rendered server-side from the
 *      installed templates + the per-student data (QR sits on the
 *      back, always).
 *
 *   4. "Download printable PDF" — A4, 300 DPI, front on page 1, back
 *      on page 2.
 *
 * Memory-conscious design: image bytes never enter the React Query
 * cache (only the small template-status JSON does). Previews use
 * <img src> and let the browser stream/cache them. A monotonic
 * `bust` counter is appended as `?v=` so re-uploading a template
 * forces every preview to refetch without a hard refresh.
 */

const ACCEPTED_TYPES = "image/png,image/jpeg";
const MAX_TEMPLATE_BYTES = 5 * 1024 * 1024; // mirrors backend cap

function prettyBytes(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return "—";
  if (n < 1024)       return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

export default function IdCardsPage() {
  const tpl       = useIdcardTemplates();
  const students  = useStudents();
  const upload    = useUploadIdcardTemplate();
  const removeTpl = useDeleteIdcardTemplate();

  // `bust` is appended as ?v= to every <img src> so a fresh upload
  // forces the browser to refetch without us having to wire React
  // Query around the image bytes themselves.
  const [bust, setBust] = useState(0);
  const bumpBust = () => setBust((n) => n + 1);

  const [query, setQuery]         = useState("");
  const [selected, setSelected]   = useState<Student | null>(null);
  const [banner, setBanner]       = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  // Auto-select the first student once data lands so the preview
  // panel doesn't sit blank.
  useEffect(() => {
    if (!selected && students.data?.rows?.length) {
      setSelected(students.data.rows[0] ?? null);
    }
  }, [students.data?.rows, selected]);

  const filteredStudents = useMemo<Student[]>(() => {
    const rows = students.data?.rows ?? [];
    const q = query.trim().toLowerCase();
    if (!q) return rows.slice(0, 200);
    return rows
      .filter((s) =>
        s.StudentID.toLowerCase().includes(q) ||
        (s.Name || "").toLowerCase().includes(q) ||
        (s.Class || "").toLowerCase().includes(q),
      )
      .slice(0, 200);
  }, [students.data?.rows, query]);

  const frontInstalled = !!tpl.data?.front?.installed;
  const backInstalled  = !!tpl.data?.back?.installed;
  const readyToRender  = frontInstalled && backInstalled && !!selected;

  async function handleUpload(side: "front" | "back", file: File) {
    setBanner(null);
    if (file.size > MAX_TEMPLATE_BYTES) {
      setBanner({
        tone: "bad",
        text: `${file.name} is ${prettyBytes(file.size)} — max 5 MB.`,
      });
      return;
    }
    try {
      await upload.mutateAsync({ side, file });
      bumpBust();
      setBanner({
        tone: "ok",
        text: `${side[0].toUpperCase() + side.slice(1)} template updated.`,
      });
    } catch (e) {
      const msg = e instanceof ApiError || e instanceof Error ? e.message : String(e);
      setBanner({ tone: "bad", text: msg });
    }
  }

  async function handleRemove(side: "front" | "back") {
    setBanner(null);
    if (!confirm(`Remove the ${side} template? You can upload a new one anytime.`)) {
      return;
    }
    try {
      await removeTpl.mutateAsync(side);
      bumpBust();
      setBanner({ tone: "ok", text: `${side[0].toUpperCase() + side.slice(1)} template removed.` });
    } catch (e) {
      const msg = e instanceof ApiError || e instanceof Error ? e.message : String(e);
      setBanner({ tone: "bad", text: msg });
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0 flex items-center gap-2">
            <IdCard className="h-6 w-6 text-brand-500" aria-hidden />
            ID cards
          </h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            Upload front + back templates, then pick a student to print.
            The QR code is automatically embedded on the back.
          </p>
        </div>
        <div className="text-meta text-text-3">
          {students.data?.rows?.length ?? 0} student(s) on roll
        </div>
      </header>

      {banner && (
        <StatusLine msg={banner} onClear={() => setBanner(null)} />
      )}

      {/* Templates */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <TemplatePanel
          side="front"
          status={tpl.data?.front}
          bust={bust}
          isUploading={upload.isPending}
          isRemoving={removeTpl.isPending}
          onUpload={(f) => handleUpload("front", f)}
          onRemove={() => handleRemove("front")}
        />
        <TemplatePanel
          side="back"
          status={tpl.data?.back}
          bust={bust}
          isUploading={upload.isPending}
          isRemoving={removeTpl.isPending}
          onUpload={(f) => handleUpload("back", f)}
          onRemove={() => handleRemove("back")}
        />
      </div>

      {/* Picker + Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-[300px,1fr] gap-4">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Pick a student</CardTitle>
              <CardSub>
                Filter by ID, name, or class. Type at least one character.
              </CardSub>
            </div>
          </CardHeader>
          <CardBody className="pt-2">
            <label className="relative block mb-3">
              <Search
                className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-text-3"
                aria-hidden
              />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search students…"
                className="
                  w-full pl-8 pr-3 py-2 text-meta
                  bg-bg border border-border rounded-md
                  focus:outline-none focus:ring-2 focus:ring-brand-500/15 focus:border-brand-500
                "
                aria-label="Search students"
              />
            </label>
            <div className="max-h-[480px] overflow-y-auto pr-1 -mr-1">
              {students.isLoading ? (
                <div className="py-8 text-center text-text-3 text-meta">
                  Loading students…
                </div>
              ) : filteredStudents.length === 0 ? (
                <div className="py-8 text-center text-text-3 text-meta">
                  No students matched.
                </div>
              ) : (
                <ul className="m-0 p-0 list-none space-y-1">
                  {filteredStudents.map((s) => {
                    const active = selected?.StudentID === s.StudentID;
                    return (
                      <li key={s.StudentID}>
                        <button
                          type="button"
                          onClick={() => setSelected(s)}
                          aria-pressed={active}
                          className={
                            "w-full text-left flex items-center gap-2 px-2.5 py-1.5 rounded-md " +
                            "transition-colors duration-fast ease-out " +
                            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/30 " +
                            (active
                              ? "bg-brand-50 text-brand-700"
                              : "hover:bg-surface-2 text-text-2")
                          }
                        >
                          <span className="font-mono tabular text-[12px] text-text-3 shrink-0">
                            {s.StudentID}
                          </span>
                          <span className="flex-1 min-w-0 truncate text-[13px] font-medium">
                            {s.Name || "—"}
                          </span>
                          <span className="text-[11px] text-text-3 shrink-0">
                            {s.Class || ""}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader>
            <div>
              <CardTitle>Preview</CardTitle>
              <CardSub>
                {readyToRender
                  ? "Front + back, rendered live from your templates."
                  : "Upload both templates and pick a student to see the preview."}
              </CardSub>
            </div>
            {selected && readyToRender && (
              <div className="flex items-center gap-2">
                <a
                  href={api.idcards.pdfUrl(selected.StudentID)}
                  className="
                    inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-[12px]
                    font-medium text-text-2 hover:bg-surface-2 hover:text-text-1
                    transition-colors duration-fast ease-out
                  "
                >
                  <Download className="h-3.5 w-3.5" aria-hidden />
                  PDF
                </a>
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  onClick={() => {
                    if (!selected) return;
                    // Open the PDF in a new tab so the operator can use
                    // the system print dialog (Ctrl/⌘ + P) on it.
                    window.open(api.idcards.pdfUrl(selected.StudentID), "_blank", "noopener");
                  }}
                >
                  <Printer className="h-3.5 w-3.5" aria-hidden />
                  Print
                </Button>
              </div>
            )}
          </CardHeader>
          <CardBody className="pt-3">
            {!readyToRender ? (
              <div className="
                grid place-items-center
                h-72 rounded-md border border-dashed border-border
                text-meta text-text-3
              ">
                <div className="text-center max-w-sm">
                  <IdCard className="h-6 w-6 mx-auto mb-2 text-text-3" />
                  <p className="m-0">
                    {(!frontInstalled || !backInstalled)
                      ? "Upload both Front and Back templates first."
                      : "Pick a student from the list to render their card."}
                  </p>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <CardSidePreview
                  label="Front"
                  src={api.idcards.frontUrl(selected!.StudentID, bust)}
                  alt={`Front of ID card for ${selected!.Name || selected!.StudentID}`}
                />
                <CardSidePreview
                  label="Back · QR"
                  src={api.idcards.backUrl(selected!.StudentID, bust)}
                  alt={`Back of ID card for ${selected!.Name || selected!.StudentID}, including QR code`}
                />
              </div>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

// ─── Small components ────────────────────────────────────────────────────

function TemplatePanel({
  side, status, bust, isUploading, isRemoving, onUpload, onRemove,
}: {
  side: "front" | "back";
  status?: {
    installed: boolean;
    filename?: string;
    size_bytes?: number;
    width?: number;
    height?: number;
    url_path?: string;
  };
  bust: number;
  isUploading: boolean;
  isRemoving: boolean;
  onUpload: (f: File) => void;
  onRemove: () => void;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const installed = !!status?.installed;
  // Stable URL for the existing template image. We have a Flask
  // /static/id_templates passthrough rewrite, but the simplest robust
  // path is the same /api/v1/idcards rendered preview using a tiny
  // placeholder student ID — we instead just point at the raw static
  // asset.
  const thumb = installed && status?.url_path
    ? `/static/${status.url_path}?v=${bust}-${status.size_bytes ?? 0}`
    : "";

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle className="capitalize">{side} template</CardTitle>
          <CardSub>
            PNG or JPG, up to 5 MB, 4000 px max on a side.
          </CardSub>
        </div>
        {installed ? (
          <Badge tone="approved" showDot>
            Installed
          </Badge>
        ) : (
          <Badge tone="neutral">Not set</Badge>
        )}
      </CardHeader>
      <CardBody className="pt-3 space-y-3">
        <div className="
          h-44 rounded-md border border-border-soft overflow-hidden
          bg-surface-2 grid place-items-center
        ">
          {installed && thumb ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={thumb}
              alt={`${side} template`}
              className="max-h-full max-w-full object-contain"
              loading="lazy"
              decoding="async"
            />
          ) : (
            <div className="text-meta text-text-3 text-center px-4">
              No {side} template uploaded yet.
              <br />
              Use the button below to upload one.
            </div>
          )}
        </div>

        <div className="flex items-center justify-between text-[11px] text-text-3">
          <span className="truncate">
            {installed
              ? `${status?.filename ?? ""} · ${
                  status?.width && status?.height
                    ? `${status.width}×${status.height}px`
                    : "—"
                }`
              : "—"}
          </span>
          <span>{installed ? prettyBytes(status?.size_bytes ?? 0) : ""}</span>
        </div>

        <input
          ref={inputRef}
          type="file"
          accept={ACCEPTED_TYPES}
          className="sr-only"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) onUpload(f);
            // Reset so picking the same file twice still fires onChange.
            if (inputRef.current) inputRef.current.value = "";
          }}
        />
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={isUploading || isRemoving}
            onClick={() => inputRef.current?.click()}
          >
            <Upload className="h-3.5 w-3.5" aria-hidden />
            {installed ? "Replace" : "Upload"} {side}
          </Button>
          {installed && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={isUploading || isRemoving}
              onClick={onRemove}
              className="text-danger-700 hover:bg-danger-50"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden />
              Remove
            </Button>
          )}
        </div>
      </CardBody>
    </Card>
  );
}

function CardSidePreview({
  label, src, alt,
}: { label: string; src: string; alt: string }) {
  // Track a tiny error flag so a 409 (template missing) shows a
  // friendly message rather than the broken-image icon.
  const [errored, setErrored] = useState(false);
  // Reset the error state when the src URL changes.
  useEffect(() => { setErrored(false); }, [src]);

  return (
    <figure className="m-0">
      <div className="
        rounded-md overflow-hidden border border-border-soft
        bg-surface-2 grid place-items-center aspect-[1011/638]
      ">
        {errored ? (
          <div className="text-center text-meta text-text-3 px-4">
            Couldn't render this side. Check the template upload.
          </div>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={src}
            alt={alt}
            loading="lazy"
            decoding="async"
            onError={() => setErrored(true)}
            className="max-h-full max-w-full object-contain"
          />
        )}
      </div>
      <figcaption className="text-meta text-text-3 mt-2 text-center">
        {label}
      </figcaption>
    </figure>
  );
}

function StatusLine({
  msg, onClear,
}: { msg: { tone: "ok" | "bad"; text: string }; onClear?: () => void }) {
  useEffect(() => {
    if (msg.tone !== "ok" || !onClear) return;
    const t = window.setTimeout(onClear, 4000);
    return () => window.clearTimeout(t);
  }, [msg, onClear]);
  const Icon = msg.tone === "ok" ? CheckCircle2 : AlertCircle;
  return (
    <div
      role="status"
      aria-live="polite"
      className={
        "inline-flex items-start gap-2 px-3 py-2 rounded-md ring-1 text-meta " +
        (msg.tone === "ok"
          ? "bg-success-50 text-success-700 ring-success-500/20"
          : "bg-danger-50 text-danger-700 ring-danger-500/20")
      }
    >
      <Icon className="h-4 w-4 mt-[1px] shrink-0" aria-hidden />
      <span>{msg.text}</span>
    </div>
  );
}
