"use client";

import { Suspense, useEffect, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { BrandMark } from "@/components/ui/brand-mark";
import { ApiError } from "@/lib/api";
import { fetchMe, login } from "@/lib/auth";

/**
 * Login screen. Outside the admin shell so it has no sidebar/topbar
 * chrome. On success, redirects to ?next=<path> or /dashboard.
 *
 * The form is wrapped in <Suspense> because it reads ?next via
 * useSearchParams(), which Next 15 requires to be inside a suspense
 * boundary when the route is statically generated.
 */
export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen grid place-items-center bg-bg">
          <div className="text-meta text-text-3">Loading…</div>
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}

function defaultLandingFor(role: string | undefined): string {
  return role === "parent" ? "/parent" : "/dashboard";
}

function LoginForm() {
  const router = useRouter();
  const sp = useSearchParams();
  const explicitNext = sp.get("next");

  const [email, setEmail] = useState("admin@school.local");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bootstrapping, setBootstrapping] = useState(true);

  // If we're already signed in, route by role unless ?next forced
  // a specific destination.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const me = await fetchMe();
      if (!cancelled && me) {
        router.replace(explicitNext || defaultLandingFor(me.role));
        return;
      }
      if (!cancelled) setBootstrapping(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [explicitNext, router]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setError(null);
    setSubmitting(true);
    try {
      const user = await login(email.trim(), password);
      router.replace(explicitNext || defaultLandingFor(user.role));
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
          ? err.message
          : "Sign-in failed.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen grid lg:grid-cols-2 bg-bg">
      {/* ── Left rail: brand canvas (hidden on small screens) ─────────── */}
      <LeftRail />

      {/* ── Right rail: the form ──────────────────────────────────────── */}
      <main className="grid place-items-center px-6 py-12">
        <div className="w-full max-w-sm">
          {/* Mobile-only brand mark */}
          <div className="flex items-center gap-2.5 mb-8 lg:hidden">
            <BrandMark size={40} />
            <div className="text-[15px] font-semibold tracking-tight">
              Attendance OS
            </div>
          </div>

          <h1 className="text-h1 font-bold text-text-1 m-0 tracking-tight">
            Welcome back
          </h1>
          <p className="text-meta text-text-3 mt-1.5 mb-8">
            Sign in with your school account to continue.
          </p>

          <form onSubmit={onSubmit} className="space-y-4" noValidate>
            <div>
              <label
                htmlFor="email"
                className="text-[12px] font-medium text-text-2 mb-1.5 block"
              >
                Email
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={submitting || bootstrapping}
                className="
                  w-full px-3.5 py-2.5
                  bg-surface border border-border rounded-lg
                  text-body text-text-1
                  placeholder:text-text-3
                  focus:outline-none focus:border-brand-500
                  focus:ring-2 focus:ring-brand-500/15
                  transition-[border-color,box-shadow] duration-base
                  disabled:opacity-60
                "
              />
            </div>
            <div>
              <label
                htmlFor="password"
                className="text-[12px] font-medium text-text-2 mb-1.5 block"
              >
                Password
              </label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={submitting || bootstrapping}
                className="
                  w-full px-3.5 py-2.5
                  bg-surface border border-border rounded-lg
                  text-body text-text-1
                  placeholder:text-text-3
                  focus:outline-none focus:border-brand-500
                  focus:ring-2 focus:ring-brand-500/15
                  transition-[border-color,box-shadow] duration-base
                  disabled:opacity-60
                "
              />
            </div>

            {error && (
              <div
                className="
                  px-3 py-2 rounded-md
                  bg-danger-50 text-danger-700
                  text-meta font-medium
                  ring-1 ring-danger-500/20
                "
                role="alert"
                aria-live="polite"
              >
                {error}
              </div>
            )}

            <Button
              type="submit"
              variant="primary"
              size="lg"
              className="w-full"
              disabled={submitting || bootstrapping}
            >
              {submitting ? "Signing in…" : "Sign in"}
            </Button>
          </form>

          <div
            className="
              text-[12px] text-text-3 mt-8 text-center
              rounded-lg bg-surface-2 border border-border-soft px-4 py-3
            "
          >
            First-boot login:{" "}
            <code className="mono text-text-2">admin@school.local</code> /{" "}
            <code className="mono text-text-2">change-me</code>
            <br />
            Rotate with{" "}
            <code className="mono text-text-2">.\run.ps1 reset-pw</code> after sign-in.
          </div>
        </div>
      </main>
    </div>
  );
}

/**
 * LeftRail — branded canvas shown on screens ≥ lg.
 *
 * If an admin has uploaded a hero image (POST /api/v1/branding/hero),
 * we render it as a fixed-cover backdrop with a dark gradient overlay
 * so foreground text stays legible regardless of the underlying photo.
 *
 * If no hero is set (or it 404s), we fall back to the original
 * brand-gradient + decorative orbs. The fallback is detected by
 * letting an offscreen <img> probe the endpoint — that way we never
 * flash the gradient on top of a successful load.
 */
function LeftRail() {
  // Hero image strategy
  // ───────────────────
  //
  // Mount once, fetch once, no retries. Compute the cache-busted src
  // ONCE in useEffect — never on a re-render, never replaced by a
  // second URL. This eliminates the cancelled-load false positive:
  // changing an in-flight <img>.src fires `onError` in Chrome/Edge,
  // which previously made the freshly-uploaded hero look broken even
  // when the network response was 200.
  //
  // Server-rendered HTML and the first CSR pass both produce zero
  // <img> elements (src is null until useEffect runs). After mount
  // the img is added with a cache-busted URL — guaranteed to bypass
  // any stale 404 the browser had cached from before the user
  // uploaded a hero.
  const [src,    setSrc]    = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setSrc(`/api/v1/branding/hero?v=${Date.now().toString(36)}`);
  }, []);

  // Treat "img is present AND hasn't errored" as the success state.
  // Pre-mount (src === null) we show the orb fallback — same visual
  // as an explicit failure, so the panel never flashes a half-state.
  const hasHero = src !== null && !failed;

  return (
    <aside
      aria-hidden
      className={
        "hidden lg:flex relative overflow-hidden text-white p-12 flex-col justify-between " +
        // Gradient always rendered so the panel never flashes white
        // and provides the brand colour underneath the hero photo.
        "bg-gradient-to-br from-brand-900 via-brand-700 to-accent-700"
      }
    >
      {/* Hero image — only ever mounted ONCE, with the final
          cache-busted URL. Removed entirely on failure so a 404
          response doesn't leave a transparent broken-image box on
          top of the gradient. */}
      {hasHero && (
        <img
          src={src!}
          alt=""
          aria-hidden
          draggable={false}
          onError={() => setFailed(true)}
          className="absolute inset-0 h-full w-full object-cover"
        />
      )}

      {/* Vignette overlay — kept SUBTLE so the actual photo dominates.
          A light wash darkens the top-left (where the "Attendance OS"
          chip sits) and the bottom (where the stats row sits) so the
          white text stays legible, while leaving the middle of the
          frame largely undimmed. Text gets a paired drop-shadow for
          the same reason — see the h2/p below. */}
      {hasHero && (
        <div
          aria-hidden
          className="absolute inset-0 bg-gradient-to-b from-black/45 via-black/10 to-black/55"
        />
      )}

      {/* Decorative orbs + dotted texture — shown when no hero is set
          OR before the img has mounted (SSR + first CSR paint). */}
      {!hasHero && (
        <>
          <div className="absolute -top-24 -left-12 h-80 w-80 rounded-full bg-white/10 blur-3xl" />
          <div className="absolute bottom-0 -right-16 h-80 w-80 rounded-full bg-accent-500/30 blur-3xl" />
          <div className="absolute inset-0 [background-image:radial-gradient(rgba(255,255,255,0.08)_1px,transparent_1px)] [background-size:24px_24px] opacity-50" />
        </>
      )}

      <div className="relative">
        <div className="flex items-center gap-3">
          <BrandMark size={48} variant="onDark" />
          <span className="text-[16px] font-semibold tracking-tight">
            Attendance OS
          </span>
        </div>
      </div>

      <div className="relative">
        <h2 className="text-[32px] leading-[1.15] font-bold tracking-tight max-w-md drop-shadow-[0_2px_8px_rgba(0,0,0,0.35)]">
          Calm, focused attendance — for the entire school day.
        </h2>
        <p className="text-[14px] text-white/80 mt-3 max-w-md leading-relaxed drop-shadow-[0_1px_4px_rgba(0,0,0,0.3)]">
          QR scanning that just works, offline-resilient, with reports the
          whole staff can actually use. Designed for clarity, built for trust.
        </p>
      </div>

      <div className="relative grid grid-cols-3 gap-3 text-[12px] text-white/80">
        <div>
          <div className="text-white text-[18px] font-semibold tabular">99.9%</div>
          <div>Uptime target</div>
        </div>
        <div>
          <div className="text-white text-[18px] font-semibold tabular">&lt; 1s</div>
          <div>Scan to record</div>
        </div>
        <div>
          <div className="text-white text-[18px] font-semibold tabular">AES</div>
          <div>At-rest backups</div>
        </div>
      </div>
    </aside>
  );
}
