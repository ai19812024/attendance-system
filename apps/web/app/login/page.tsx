"use client";

import {
  Suspense,
  useEffect,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Eye,
  EyeOff,
  Lock,
  ShieldCheck,
  Sparkles,
  AlertTriangle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { BrandMark } from "@/components/ui/brand-mark";
import { ApiError } from "@/lib/api";
import { fetchMe, login } from "@/lib/auth";

/**
 * Login screen.
 *
 * Outside the admin shell so it has no sidebar/topbar chrome. On success
 * the route resolves to ?next=<path> or the role-appropriate landing
 * page.
 *
 * v3.8 — polish pass.
 *
 *   * Password show/hide toggle (consistent with /users + change-password
 *     modal).
 *   * Caps-Lock warning surfaced inline so the operator never has to
 *     guess why the password failed.
 *   * Fade-in/slide-up animation on the form card for a calmer feel.
 *   * Trust strip: "Local install · CSRF protected · TLS in transit" so
 *     prospective customers see the security posture on the first screen
 *     they ever look at.
 *   * Default-credentials hint is only rendered when
 *     NEXT_PUBLIC_SHOW_FIRST_BOOT_HINT is true. In a production build the
 *     hint is omitted entirely — never ship default passwords in the UI
 *     of a sellable product.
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

  const [email,       setEmail]       = useState("");
  const [password,    setPassword]    = useState("");
  const [showPw,      setShowPw]      = useState(false);
  const [capsLock,    setCapsLock]    = useState(false);
  const [submitting,  setSubmitting]  = useState(false);
  const [error,       setError]       = useState<string | null>(null);
  const [bootstrapping, setBootstrapping] = useState(true);

  // Pre-fill admin@school.local on a fresh first-boot so an installer
  // user doesn't have to type it. We still REQUIRE them to type the
  // password — the default is shown in the help strip below only when
  // the build flag is on (default off in production).
  useEffect(() => {
    if (process.env.NEXT_PUBLIC_PREFILL_ADMIN_EMAIL === "true") {
      setEmail("admin@school.local");
    }
  }, []);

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

  function onPwKey(e: KeyboardEvent<HTMLInputElement>) {
    // KeyboardEvent.getModifierState() is supported in every evergreen
    // browser. We use it instead of guessing from key codes so the
    // detection is locale-correct.
    setCapsLock(e.getModifierState && e.getModifierState("CapsLock"));
  }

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

  const showHint = process.env.NEXT_PUBLIC_SHOW_FIRST_BOOT_HINT === "true";

  return (
    <div className="min-h-screen grid lg:grid-cols-2 bg-bg">
      <LeftRail />

      <main className="grid place-items-center px-6 py-12">
        {/* Subtle entrance: form fades + lifts ~6px on mount. Pure CSS
            so it doesn't block hydration. Respects reduced-motion via
            the global token in app.css. */}
        <div className="w-full max-w-sm animate-[fadeUp_240ms_ease-out_both]">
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
                placeholder="you@school.example"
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
                className="text-[12px] font-medium text-text-2 mb-1.5 block flex items-center justify-between"
              >
                <span>Password</span>
                {capsLock && (
                  <span
                    className="inline-flex items-center gap-1 text-warning-700 font-medium"
                    role="status"
                    aria-live="polite"
                  >
                    <AlertTriangle className="h-3 w-3" aria-hidden />
                    Caps Lock
                  </span>
                )}
              </label>
              <div className="relative">
                <input
                  id="password"
                  type={showPw ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onKeyDown={onPwKey}
                  onKeyUp={onPwKey}
                  disabled={submitting || bootstrapping}
                  placeholder="••••••••"
                  className="
                    w-full pr-10 px-3.5 py-2.5
                    bg-surface border border-border rounded-lg
                    text-body text-text-1
                    placeholder:text-text-3
                    focus:outline-none focus:border-brand-500
                    focus:ring-2 focus:ring-brand-500/15
                    transition-[border-color,box-shadow] duration-base
                    disabled:opacity-60
                  "
                />
                <button
                  type="button"
                  onClick={() => setShowPw((s) => !s)}
                  tabIndex={-1}
                  aria-label={showPw ? "Hide password" : "Show password"}
                  className="
                    absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-md
                    text-text-3 hover:text-text-1 hover:bg-surface-2
                    transition-colors duration-fast
                  "
                >
                  {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {error && (
              <div
                className="
                  px-3 py-2 rounded-md
                  bg-danger-50 text-danger-700
                  text-meta font-medium
                  ring-1 ring-danger-500/20
                  animate-[fadeUp_180ms_ease-out_both]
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
              className="w-full relative overflow-hidden group"
              disabled={submitting || bootstrapping}
            >
              {/* Sheen highlight on hover — small detail that makes the
                  CTA feel premium without being noisy. Disabled state
                  pointer-events:none kills the effect automatically. */}
              <span
                aria-hidden
                className="
                  absolute inset-0 -translate-x-full
                  bg-gradient-to-r from-transparent via-white/20 to-transparent
                  group-hover:translate-x-full
                  transition-transform duration-700 ease-out
                "
              />
              <span className="relative">
                {submitting ? "Signing in…" : "Sign in"}
              </span>
            </Button>
          </form>

          {/* Trust strip — silently reassures the operator. */}
          <ul className="
            mt-6 flex flex-wrap items-center justify-center gap-x-4 gap-y-1
            text-[11px] text-text-3
          ">
            <li className="inline-flex items-center gap-1">
              <Lock className="h-3 w-3" aria-hidden />
              Local install
            </li>
            <li className="inline-flex items-center gap-1">
              <ShieldCheck className="h-3 w-3" aria-hidden />
              CSRF protected
            </li>
            <li className="inline-flex items-center gap-1">
              <Sparkles className="h-3 w-3" aria-hidden />
              Encrypted at rest
            </li>
          </ul>

          {showHint && (
            <div
              className="
                text-[12px] text-text-3 mt-6 text-center
                rounded-lg bg-surface-2 border border-border-soft px-4 py-3
              "
            >
              First-boot login:{" "}
              <code className="mono text-text-2">admin@school.local</code> /{" "}
              <code className="mono text-text-2">change-me</code>
              <br />
              Rotate from <strong>Users → Change password</strong> after sign-in.
            </div>
          )}
        </div>
      </main>

      {/* Inline keyframes — kept here so the login bundle is
          self-contained and we don't pollute global app.css with a
          one-off animation. Tailwind 4 picks these up via the [...]
          arbitrary-value bracket syntax above. */}
      <style jsx global>{`
        @keyframes fadeUp {
          from { opacity: 0; transform: translateY(6px); }
          to   { opacity: 1; transform: translateY(0); }
        }
        @media (prefers-reduced-motion: reduce) {
          .animate-\\[fadeUp_240ms_ease-out_both\\],
          .animate-\\[fadeUp_180ms_ease-out_both\\] {
            animation: none !important;
          }
        }
      `}</style>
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
 * Falls back to brand-gradient + decorative orbs when no hero is set.
 */
function LeftRail() {
  const [src,    setSrc]    = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setSrc(`/api/v1/branding/hero?v=${Date.now().toString(36)}`);
  }, []);

  const hasHero = src !== null && !failed;

  return (
    <aside
      aria-hidden
      className={
        "hidden lg:flex relative overflow-hidden text-white p-12 flex-col justify-between " +
        "bg-gradient-to-br from-brand-900 via-brand-700 to-accent-700"
      }
    >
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

      {hasHero && (
        <div
          aria-hidden
          className="absolute inset-0 bg-gradient-to-b from-black/45 via-black/10 to-black/55"
        />
      )}

      {!hasHero && (
        <>
          <div className="absolute -top-24 -left-12 h-80 w-80 rounded-full bg-white/10 blur-3xl animate-[orb_18s_ease-in-out_infinite]" />
          <div className="absolute bottom-0 -right-16 h-80 w-80 rounded-full bg-accent-500/30 blur-3xl animate-[orb_22s_ease-in-out_-6s_infinite]" />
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
        <p className="text-[14px] text-white/85 mt-3 max-w-md leading-relaxed drop-shadow-[0_1px_4px_rgba(0,0,0,0.3)]">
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

      <style jsx global>{`
        @keyframes orb {
          0%, 100% { transform: translate3d(0, 0, 0) scale(1); }
          50%      { transform: translate3d(12px, -8px, 0) scale(1.04); }
        }
        @media (prefers-reduced-motion: reduce) {
          .animate-\\[orb_18s_ease-in-out_infinite\\],
          .animate-\\[orb_22s_ease-in-out_-6s_infinite\\] {
            animation: none !important;
          }
        }
      `}</style>
    </aside>
  );
}
