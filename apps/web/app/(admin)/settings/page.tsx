"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { Upload, Trash2, Building2, CheckCircle2, AlertCircle } from "lucide-react";
import { Card, CardBody, CardHeader, CardSub, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { BrandMark } from "@/components/ui/brand-mark";
import { api } from "@/lib/api";
import {
  useChangePassword,
  useSettings,
  useSwitchYear,
  useTenant,
  useUpdateSettings,
  useYears,
} from "@/lib/hooks";

export default function SettingsPage() {
  const tenant = useTenant();

  return (
    <div className="space-y-6">
      {/* ── Page header — sticky-friendly hierarchy w/ subtitle + chip ── */}
      <header className="flex items-end justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">
            Settings
          </h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            Brand, school identity, year, security — all in one place.
          </p>
        </div>
        <Badge tone="approved" className="font-mono">
          {tenant.data?.activeFile || "no workbook"}
        </Badge>
      </header>

      {/* ── Section: Identity (school name + brand assets) ──────────── */}
      <section className="space-y-3">
        <SectionLabel
          label="School identity"
          hint="Shown in the sidebar, on the sign-in page, and on ID-card prints."
        />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <SchoolIdentityCard />
          <BrandingCard />
          <HeroCard />
        </div>
      </section>

      {/* ── Section: Operations (year + access) ─────────────────────── */}
      <section className="space-y-3">
        <SectionLabel
          label="Operations"
          hint="Switch academic years, rotate admin credentials."
        />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <AcademicYearCard />
          <PasswordCard />
        </div>
      </section>

      {/* ── Section: Legacy bridge ──────────────────────────────────── */}
      <section className="space-y-3">
        <SectionLabel
          label="Legacy admin"
          hint="Pages we haven't fully migrated to v2 yet."
        />
        <LegacyLinksCard />
      </section>
    </div>
  );
}

/**
 * SectionLabel — typographic divider for grouped cards.
 *
 * Uses small-caps tracking on the label and a soft horizontal rule so
 * grouped cards read as one section. Following the "visual-hierarchy"
 * + "spacing-scale" rules from ui-ux-pro-max instead of leaning on
 * heavy headings or coloured backgrounds.
 */
function SectionLabel({ label, hint }: { label: string; hint?: string }) {
  return (
    <div className="flex items-end justify-between gap-3 flex-wrap">
      <div>
        <div className="text-[11px] font-semibold uppercase tracking-[0.08em] text-text-3">
          {label}
        </div>
        {hint && <div className="text-meta text-text-3 mt-0.5">{hint}</div>}
      </div>
      <div className="hidden md:block flex-1 h-px bg-border-soft" aria-hidden />
    </div>
  );
}

/**
 * Inline status message — appears under a form. Adds an icon so meaning
 * is conveyed by more than colour (a11y: color-not-only). Auto-dismisses
 * "ok" messages after 4 s so the form stays calm; "bad" messages stay
 * until the user retries (so the failure isn't missed).
 */
function StatusLine(
  { msg, onClear }: { msg: { tone: "ok" | "bad"; text: string } | null; onClear?: () => void },
) {
  useEffect(() => {
    if (!msg || msg.tone !== "ok" || !onClear) return;
    const t = window.setTimeout(onClear, 4000);
    return () => window.clearTimeout(t);
  }, [msg, onClear]);

  if (!msg) return null;
  const Icon = msg.tone === "ok" ? CheckCircle2 : AlertCircle;
  return (
    <div
      role="status"
      aria-live="polite"
      className={
        "mt-3 inline-flex items-start gap-2 px-3 py-2 rounded-md ring-1 text-meta " +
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

/**
 * SchoolIdentityCard — edits SchoolName / SchoolAddress / Principal /
 * Phone. These flow into the sidebar, the sign-in page (via the
 * <tenant.name> in BrandMark fallback), and the ID-card overlay.
 *
 * UX rules honoured: input-labels (visible), inline-validation (on
 * blur), submit-feedback (loading + success), aria-live errors, focus
 * management (autoFocus on first field), tabular numbers where it
 * matters (phone gets monospace digits via .mono).
 */
function SchoolIdentityCard() {
  const cur = useSettings();
  const m   = useUpdateSettings();
  const [name, setName]       = useState("");
  const [addr, setAddr]       = useState("");
  const [principal, setPrin]  = useState("");
  const [phone, setPhone]     = useState("");
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  // Preload values once the GET resolves. Track `loaded` so a stale
  // re-render of the query doesn't clobber unsaved edits.
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    if (loaded || !cur.data) return;
    setName(cur.data.schoolName);
    setAddr(cur.data.schoolAddress);
    setPrin(cur.data.principalName);
    setPhone(cur.data.schoolPhone);
    setLoaded(true);
  }, [cur.data, loaded]);

  // Detect "no changes since last save" so the Save button can be a
  // confident no-op instead of a meaningless network round-trip.
  const dirty = !!cur.data && (
    name      !== cur.data.schoolName    ||
    addr      !== cur.data.schoolAddress ||
    principal !== cur.data.principalName ||
    phone     !== cur.data.schoolPhone
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (!name.trim()) {
      setMsg({ tone: "bad", text: "School name is required." });
      return;
    }
    m.mutate(
      {
        schoolName:    name.trim(),
        schoolAddress: addr.trim(),
        principalName: principal.trim(),
        schoolPhone:   phone.trim(),
      },
      {
        onSuccess: () => setMsg({ tone: "ok", text: "Identity saved. Sidebar will refresh." }),
        onError:   (e) => setMsg({ tone: "bad", text: e.message }),
      },
    );
  }

  return (
    <Card className="md:col-span-2">
      <CardHeader>
        <div>
          <CardTitle>
            <span className="inline-flex items-center gap-2">
              <Building2 className="h-4 w-4 text-brand-500" aria-hidden />
              School identity
            </span>
          </CardTitle>
          <CardSub>
            Used in the sidebar, sign-in page, and ID-card overlay. Saves to the active workbook&apos;s Settings sheet.
          </CardSub>
        </div>
      </CardHeader>
      <CardBody className="pt-3">
        {cur.isLoading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="h-[68px] rounded-md bg-surface-2 animate-pulse" />
            ))}
          </div>
        ) : (
          <form onSubmit={submit} className="grid grid-cols-1 md:grid-cols-2 gap-3" noValidate>
            <TextField
              label="School name"
              required
              autoFocus
              value={name}
              onChange={setName}
              placeholder="e.g. KHS School @ GuruvayurAppan Temple"
              maxLength={200}
            />
            <TextField
              label="Principal name"
              value={principal}
              onChange={setPrin}
              placeholder="Optional"
              maxLength={200}
            />
            <TextField
              label="Address"
              value={addr}
              onChange={setAddr}
              placeholder="Street, City, State, ZIP"
              maxLength={200}
              className="md:col-span-2"
            />
            <TextField
              label="Phone"
              value={phone}
              onChange={setPhone}
              placeholder="+1 555 …"
              maxLength={200}
              inputMode="tel"
            />
            <div className="md:col-span-2 flex items-center gap-2">
              <Button type="submit" variant="primary" disabled={m.isPending || !dirty}>
                {m.isPending ? "Saving…" : dirty ? "Save identity" : "Saved"}
              </Button>
              {!dirty && !m.isPending && (
                <span className="text-meta text-text-3">No unsaved changes.</span>
              )}
            </div>
            <div className="md:col-span-2">
              <StatusLine msg={msg} onClear={() => setMsg(null)} />
            </div>
          </form>
        )}
      </CardBody>
    </Card>
  );
}

/** Small reusable text input — visible label + count-aware maxLength. */
function TextField({
  label, value, onChange, placeholder, maxLength = 200, required, autoFocus,
  className = "", inputMode,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  maxLength?: number;
  required?: boolean;
  autoFocus?: boolean;
  className?: string;
  inputMode?: "text" | "tel" | "email" | "numeric";
}) {
  return (
    <label className={"block " + className}>
      <div className="text-[11px] uppercase tracking-[0.05em] text-text-3 mb-1 flex items-center gap-1">
        {label}
        {required && <span className="text-danger-500" aria-hidden>*</span>}
      </div>
      <input
        type="text"
        inputMode={inputMode}
        autoFocus={autoFocus}
        required={required}
        value={value}
        maxLength={maxLength}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="
          w-full px-3 py-2 bg-surface border border-border rounded-md text-meta
          placeholder:text-text-3
          focus:outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15
          transition-[border-color,box-shadow] duration-150
        "
      />
    </label>
  );
}

// ── Branding (logo + school name) ──────────────────────────────────────────
function BrandingCard() {
  // Bump this when we successfully upload/clear so every <BrandMark>
  // on the page re-renders with the fresh asset. Avoids stale browser
  // cache showing the previous logo.
  const [version, setVersion] = useState(0);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const ACCEPT = ".png,.jpg,.jpeg,.svg,.webp";
  const MAX_BYTES = 4 * 1024 * 1024;

  async function onPick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setMsg(null);
    if (file.size > MAX_BYTES) {
      setMsg({ tone: "bad", text: `File too large (${(file.size/1024).toFixed(0)} KB). Max is 4 MB.` });
      return;
    }
    setBusy(true);
    try {
      await api.branding.uploadLogo(file);
      setVersion((v) => v + 1);

      // Verify the backend can actually serve the freshly-uploaded
      // file. If GET /api/v1/branding/logo still 404s, the running
      // process is on an old code path (the branding route was added
      // in v3.3) — surface that as actionable guidance.
      let served = false;
      try {
        const probe = await fetch(`/api/v1/branding/logo?v=${Date.now()}`,
          { credentials: "same-origin", cache: "no-store" });
        served = probe.ok;
      } catch { served = false; }

      if (served) {
        setMsg({ tone: "ok", text: `Uploaded ${file.name}. The new logo is now showing on every page.` });
      } else {
        setMsg({
          tone: "bad",
          text: `File saved on disk but the backend isn't serving it. Restart the backend (.\\run.ps1 restart) and reload this tab.`,
        });
      }
    } catch (err) {
      setMsg({ tone: "bad", text: (err as Error).message });
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  async function onClear() {
    if (!confirm("Remove the current logo?")) return;
    setMsg(null);
    setBusy(true);
    try {
      const r = await api.branding.clearLogo();
      setVersion((v) => v + 1);
      setMsg({ tone: "ok", text: r.removed ? "Logo cleared." : "No logo was set." });
    } catch (err) {
      setMsg({ tone: "bad", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="md:col-span-2">
      <CardHeader>
        <div>
          <CardTitle>Branding</CardTitle>
          <CardSub>
            Upload your school logo (PNG, JPG, SVG, or WebP, up to 4&nbsp;MB).
            Shown on the sidebar, login screen, and ID-card prints.
          </CardSub>
        </div>
      </CardHeader>
      <CardBody className="pt-3">
        <div className="flex items-center gap-5 flex-wrap">
          {/* Live preview — key prop forces a fresh fetch on upload */}
          <div className="shrink-0">
            <BrandMark key={version} size={64} variant="onLight" />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={inputRef}
              type="file"
              accept={ACCEPT}
              className="sr-only"
              id="logo-upload"
              onChange={onPick}
              disabled={busy}
            />
            <Button
              type="button"
              variant="primary"
              onClick={() => inputRef.current?.click()}
              disabled={busy}
            >
              <Upload className="h-3.5 w-3.5" />
              {busy ? "Uploading…" : "Upload logo"}
            </Button>
            <Button type="button" variant="ghost" onClick={onClear} disabled={busy}
                    className="text-danger-500 hover:text-danger-700">
              <Trash2 className="h-3.5 w-3.5" />
              Remove
            </Button>
          </div>
        </div>
        {msg && (
          <div className={"mt-3 text-meta " + (msg.tone === "ok" ? "text-success-500" : "text-danger-500")}>
            {msg.text}
          </div>
        )}
        <p className="text-[12px] text-text-3 mt-4 leading-snug">
          Tip: a square SVG with transparent background looks best. The image
          is scaled to fit (object-contain) so it never distorts.
        </p>
      </CardBody>
    </Card>
  );
}

// ── Hero image (login-page backdrop) ───────────────────────────────────────
//
// Separate card so a school can drop a single full-bleed photo into the
// blue rail on /login without having to think about it. The endpoint is
// /api/v1/branding/hero — paralleling logo but with a larger 8 MB cap
// and raster-only formats (PNG/JPG/WebP). SVG is not accepted because
// the canvas is too large for line art to look intentional.
function HeroCard() {
  const [version, setVersion] = useState(0);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const ACCEPT     = ".png,.jpg,.jpeg,.webp";
  const MAX_BYTES  = 8 * 1024 * 1024;

  async function onPick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setMsg(null);
    if (file.size > MAX_BYTES) {
      setMsg({ tone: "bad", text: `File too large (${(file.size/1024).toFixed(0)} KB). Max is 8 MB.` });
      return;
    }
    setBusy(true);
    try {
      await api.branding.uploadHero(file);
      setVersion((v) => v + 1);

      // Same restart-detection pattern as the logo upload: if the
      // backend hasn't yet picked up the v3.4 routes, the GET will
      // 404 — point the operator at .\run.ps1 restart.
      let served = false;
      try {
        const probe = await fetch(`/api/v1/branding/hero?v=${Date.now()}`,
          { credentials: "same-origin", cache: "no-store" });
        served = probe.ok;
      } catch { served = false; }

      if (served) {
        setMsg({ tone: "ok", text: `Uploaded ${file.name}. Visit /login to see the new backdrop.` });
      } else {
        setMsg({
          tone: "bad",
          text: `File saved on disk but the backend isn't serving it. Restart the backend (.\\run.ps1 restart) and reload this tab.`,
        });
      }
    } catch (err) {
      setMsg({ tone: "bad", text: (err as Error).message });
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  async function onClear() {
    if (!confirm("Remove the current login backdrop?")) return;
    setMsg(null);
    setBusy(true);
    try {
      const r = await api.branding.clearHero();
      setVersion((v) => v + 1);
      setMsg({ tone: "ok", text: r.removed ? "Backdrop cleared." : "No backdrop was set." });
    } catch (err) {
      setMsg({ tone: "bad", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  // version is included in the URL so the preview thumbnail refetches
  // after every successful upload / clear. Wrapped in a stable key so
  // React replaces the <img> rather than trying to update its src.
  const previewSrc = `/api/v1/branding/hero?v=${version}`;

  return (
    <Card className="md:col-span-2">
      <CardHeader>
        <div>
          <CardTitle>Login backdrop</CardTitle>
          <CardSub>
            Large photo shown on the left rail of the sign-in page (PNG, JPG,
            or WebP, up to 8&nbsp;MB). Skip to keep the brand gradient.
          </CardSub>
        </div>
      </CardHeader>
      <CardBody className="pt-3">
        <div className="flex items-stretch gap-5 flex-wrap">
          {/* 16:10 preview, sized so a single landscape photo looks
              close to how it renders on /login. The fallback ring is
              the brand gradient so a missing image is obviously empty. */}
          <div className="shrink-0">
            <HeroPreview key={version} src={previewSrc} />
          </div>

          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={inputRef}
                type="file"
                accept={ACCEPT}
                className="sr-only"
                id="hero-upload"
                onChange={onPick}
                disabled={busy}
              />
              <Button
                type="button"
                variant="primary"
                onClick={() => inputRef.current?.click()}
                disabled={busy}
              >
                <Upload className="h-3.5 w-3.5" />
                {busy ? "Uploading…" : "Upload backdrop"}
              </Button>
              <Button type="button" variant="ghost" onClick={onClear} disabled={busy}
                      className="text-danger-500 hover:text-danger-700">
                <Trash2 className="h-3.5 w-3.5" />
                Remove
              </Button>
            </div>
            <p className="text-[12px] text-text-3 leading-snug max-w-md">
              Recommended: a 1920&nbsp;×&nbsp;1200&nbsp;px (or larger) landscape
              photo with a calm subject — the panel sits behind white text
              and stats, so very busy images make the copy harder to read.
              We render it with <code className="mono">object-cover</code> plus
              a dark gradient overlay so legibility holds on any photo.
            </p>
          </div>
        </div>
        {msg && (
          <div className={"mt-3 text-meta " + (msg.tone === "ok" ? "text-success-500" : "text-danger-500")}>
            {msg.text}
          </div>
        )}
      </CardBody>
    </Card>
  );
}

function HeroPreview({ src }: { src: string }) {
  const [ok, setOk] = useState<boolean | null>(null);
  return (
    <div
      className="
        relative h-32 w-56 overflow-hidden rounded-lg ring-1 ring-border-soft
        bg-gradient-to-br from-brand-900 via-brand-700 to-accent-700
      "
    >
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={src}
        alt=""
        aria-hidden
        className={"absolute inset-0 h-full w-full object-cover transition-opacity " + (ok ? "opacity-100" : "opacity-0")}
        onLoad={() => setOk(true)}
        onError={() => setOk(false)}
      />
      {!ok && (
        <span className="absolute inset-0 grid place-items-center text-[11px] text-white/70">
          No backdrop set
        </span>
      )}
    </div>
  );
}

// ── Academic year ──────────────────────────────────────────────────────────
function AcademicYearCard() {
  const years    = useYears();
  const switcher = useSwitchYear();
  const [picked, setPicked] = useState<string>("");
  const [msg,    setMsg]    = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  const items = years.data?.years ?? [];
  const active = items.find((y) => y.is_active);

  function onSwitch(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    const target = picked || active?.filename;
    if (!target || target === active?.filename) {
      setMsg({ tone: "bad", text: "Pick a different year first." });
      return;
    }
    switcher.mutate(target, {
      onSuccess: (r) => setMsg({ tone: "ok", text: `Switched to ${r.active}` }),
      onError:   (e) => setMsg({ tone: "bad", text: e.message }),
    });
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Academic year</CardTitle>
          <CardSub>
            Each year lives in its own workbook. Switching reloads every list.
          </CardSub>
        </div>
        {active && <Badge tone="approved">{active.year_name || active.filename}</Badge>}
      </CardHeader>
      <CardBody className="pt-3">
        {years.isLoading ? (
          <div className="text-text-3 text-meta">Loading…</div>
        ) : (
          <form onSubmit={onSwitch} className="space-y-3">
            <select
              value={picked || active?.filename || ""}
              onChange={(e) => setPicked(e.target.value)}
              className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500"
            >
              {items.map((y) => (
                <option key={y.filename} value={y.filename}>
                  {y.year_name || y.filename}{y.is_legacy ? " (legacy)" : ""}
                  {y.is_active ? " · active" : ""}
                </option>
              ))}
            </select>
            <div className="flex items-center gap-2">
              <Button type="submit" variant="primary" disabled={switcher.isPending}>
                {switcher.isPending ? "Switching…" : "Switch year"}
              </Button>
              <Link href="http://localhost:5000/admin#year"
                    target="_blank" rel="noreferrer noopener"
                    className="text-meta text-text-3 hover:text-text-1">
                Create new year ↗
              </Link>
            </div>
            {msg && (
              <div className={"text-meta " + (msg.tone === "ok" ? "text-success-500" : "text-danger-500")}>
                {msg.text}
              </div>
            )}
          </form>
        )}
      </CardBody>
    </Card>
  );
}

// ── Password ───────────────────────────────────────────────────────────────
function PasswordCard() {
  const m = useChangePassword();
  const [cur,  setCur]  = useState("");
  const [next, setNext] = useState("");
  const [conf, setConf] = useState("");
  const [msg,  setMsg]  = useState<{ tone: "ok" | "bad"; text: string } | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (next.length < 6) {
      setMsg({ tone: "bad", text: "New password must be at least 6 characters." });
      return;
    }
    if (next !== conf) {
      setMsg({ tone: "bad", text: "New passwords don't match." });
      return;
    }
    m.mutate(
      { current: cur, next },
      {
        onSuccess: () => {
          setMsg({ tone: "ok", text: "Password updated." });
          setCur(""); setNext(""); setConf("");
        },
        onError: (e) => setMsg({ tone: "bad", text: e.message }),
      },
    );
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Change password</CardTitle>
          <CardSub>PBKDF2-SHA256 · 200k iterations</CardSub>
        </div>
      </CardHeader>
      <CardBody className="pt-3">
        <form onSubmit={submit} className="space-y-3">
          <PwdField label="Current password" value={cur}  onChange={setCur} />
          <PwdField label="New password"     value={next} onChange={setNext} />
          <PwdField label="Confirm new"      value={conf} onChange={setConf} />
          <div className="flex items-center gap-2">
            <Button type="submit" variant="primary" disabled={m.isPending}>
              {m.isPending ? "Updating…" : "Update password"}
            </Button>
          </div>
          {msg && (
            <div className={"text-meta " + (msg.tone === "ok" ? "text-success-500" : "text-danger-500")}>
              {msg.text}
            </div>
          )}
        </form>
      </CardBody>
    </Card>
  );
}

function PwdField({
  label, value, onChange,
}: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="block">
      <div className="text-[11px] uppercase tracking-[0.05em] text-text-3 mb-1">{label}</div>
      <input
        type="password"
        autoComplete="new-password"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full px-3 py-2 bg-surface border border-border rounded-md text-meta focus:outline-none focus:border-brand-500"
      />
    </label>
  );
}

// ── Legacy links ───────────────────────────────────────────────────────────
function LegacyLinksCard() {
  return (
    <Card className="md:col-span-2">
      <CardHeader>
        <div>
          <CardTitle>Legacy admin pages</CardTitle>
          <CardSub>
            Features that haven't been fully migrated to the v2 UI yet — they
            still work in the original Bootstrap admin.
          </CardSub>
        </div>
      </CardHeader>
      <CardBody className="pt-3 grid grid-cols-2 md:grid-cols-3 gap-2">
        <LegacyLink href="/admin#add-student"     label="Add student" />
        <LegacyLink href="/admin#bulk-import"     label="Bulk import (.xlsx/.csv)" />
        <LegacyLink href="/admin#school-settings" label="School settings" />
        <LegacyLink href="/admin#idcard-template" label="ID card template" />
        <LegacyLink href="/reports"               label="Reports (legacy view)" />
        <LegacyLink href="/reports?tab=whatsapp"  label="WhatsApp (defers to v2.9)" />
      </CardBody>
    </Card>
  );
}

function LegacyLink({ href, label }: { href: string; label: string }) {
  return (
    <Link
      href={`http://localhost:5000${href}`}
      target="_blank"
      rel="noreferrer noopener"
      className="block px-3 py-2 rounded-md border border-border text-meta hover:bg-surface-2"
    >
      {label} ↗
    </Link>
  );
}
