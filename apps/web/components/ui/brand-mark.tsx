"use client";

import { useEffect, useState } from "react";
import { cn } from "@/lib/cn";

/**
 * BrandMark — reusable logo display.
 *
 * Strategy
 *   1. Try /api/v1/branding/logo. If 200, render the <img>.
 *   2. On 404 / network error, fall back to the letter mark — keeps a
 *      crisp identity even before an operator uploads anything.
 *
 * Why an <img> tag (not next/image): the logo is admin-uploaded, lives
 * outside Next's static asset pipeline, and varies per install. The
 * native <img> is fine here; we set width/height to prevent CLS.
 *
 * Variants
 *   default  — square chip with brand gradient ring (sidebar / topbar).
 *   onLight  — same, but white surface backing (use on coloured panels).
 *   onDark   — translucent surface with white text for the dark hero
 *              (left rail of the login page).
 *
 * Sizes follow the design-token scale (32 / 40 / 48 / 64 px).
 */

interface BrandMarkProps {
  size?: 32 | 40 | 48 | 64;
  variant?: "default" | "onLight" | "onDark";
  /** Fallback text shown when no logo is set. Defaults to first letter
   *  of the school name or "A". Two characters max. */
  fallback?: string;
  /** Extra classes — for one-off positioning tweaks. */
  className?: string;
  /** Optional explicit alt text — defaults to "School logo". */
  alt?: string;
}

export function BrandMark({
  size = 40,
  variant = "default",
  fallback,
  className,
  alt = "School logo",
}: BrandMarkProps) {
  // useState so we only fall back once. Setting failed=true on the first
  // onError disables the <img> for subsequent renders; React Query etc.
  // don't refetch a static asset.
  const [failed, setFailed] = useState(false);

  // Cache-bust per mount. Without this, a 404 response from before the
  // logo was uploaded gets remembered by the browser's image cache and
  // we keep showing the letter fallback even after a successful upload.
  //
  // Critical: compute the token in useEffect, NOT in render. If we did
  // `useMemo(() => Date.now(), [])` the server and client would produce
  // different values, triggering a React hydration mismatch that
  // aborts hydration of the surrounding subtree (e.g. the login
  // LeftRail) and prevents its effects from running.
  const [token, setToken] = useState<string | null>(null);
  useEffect(() => {
    setToken(Date.now().toString(36));
  }, []);
  const src = token
    ? `/api/v1/branding/logo?v=${token}`
    : `/api/v1/branding/logo`;
  const letter = (fallback || "A").slice(0, 2).toUpperCase();

  const chipBase = cn(
    "relative grid place-items-center select-none shrink-0",
    "rounded-xl overflow-hidden",
    {
      "ring-1 ring-inset ring-white/20 bg-white/10 backdrop-blur text-white":
        variant === "onDark",
      "ring-1 ring-inset ring-border-soft bg-surface text-text-1 shadow-ring":
        variant === "onLight",
      // default — brand gradient chip
      "text-text-on-brand bg-gradient-to-br from-brand-500 to-accent-500 shadow-brand":
        variant === "default",
    },
    className,
  );

  const px   = { 32: "h-8 w-8 text-[12px]",
                 40: "h-10 w-10 text-[14px]",
                 48: "h-12 w-12 text-[16px]",
                 64: "h-16 w-16 text-[22px]" }[size];

  return (
    <span className={cn(chipBase, px)} aria-label={alt}>
      {!failed && (
        <img
          src={src}
          alt=""
          width={size}
          height={size}
          // The logo should fill the chip cleanly without distortion.
          // object-contain keeps SVGs & wide marks readable; the inset
          // padding gives a little breathing room.
          className="absolute inset-0 h-full w-full object-contain p-1.5"
          onError={() => setFailed(true)}
          // Decorative on screens with custom logos — fallback letter
          // gets the aria role through the outer span.
          aria-hidden
          draggable={false}
        />
      )}
      {failed && (
        <span className="font-bold tracking-tight relative">
          {letter}
        </span>
      )}
      {/* Subtle inset highlight, kept on top so it works for both
          the image and the fallback letter. */}
      {variant === "default" && (
        <span
          aria-hidden
          className="absolute inset-0 rounded-xl ring-1 ring-inset ring-white/20"
        />
      )}
    </span>
  );
}
