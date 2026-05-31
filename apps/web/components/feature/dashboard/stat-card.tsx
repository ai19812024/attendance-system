import { cn } from "@/lib/cn";

/**
 * StatCard — v3.2 KPI tile.
 *
 * Visual recipe:
 *   * Soft elevated surface with a 1px gradient rim (`gradient-ring`).
 *   * Tabular KPI number (38px) so digits stay aligned across columns.
 *   * Sparkline anchored bottom-right, area-fill tinted by the trend tone.
 *   * AI-flagged tile gets a warm aurora background to mark provenance.
 */

interface StatCardProps {
  label: string;
  value: number | string;
  hint?: string;
  delta?: string;
  deltaTone?: "up" | "down" | "neutral";
  /** Spark polyline points in 64×24 viewport space. */
  spark?: string;
  sparkStroke?: string;
  ai?: boolean;
}

const TONE_TEXT: Record<NonNullable<StatCardProps["deltaTone"]>, string> = {
  up:      "text-success-500",
  down:    "text-danger-500",
  neutral: "text-text-3",
};

export function StatCard({
  label,
  value,
  hint,
  delta,
  deltaTone = "neutral",
  spark,
  sparkStroke = "var(--c-text-3)",
  ai,
}: StatCardProps) {
  return (
    <div
      className={cn(
        "relative overflow-hidden isolate",
        "rounded-xl border bg-surface",
        "p-5 lift",
        ai
          ? // AI tile — warm aurora + dotted accent rim
            "border-warning-500/30 shadow-e2"
          : "border-border-soft shadow-e1 ring-1 ring-black/[0.02]",
      )}
    >
      {/* Background gradient — subtle, sits behind everything */}
      <div
        aria-hidden
        className={cn(
          "absolute inset-0 -z-10",
          ai
            ? "bg-[radial-gradient(120%_80%_at_0%_0%,color-mix(in_srgb,var(--c-warning-500)_18%,transparent),transparent_60%)]"
            : "bg-[radial-gradient(140%_100%_at_0%_-10%,color-mix(in_srgb,var(--c-brand-500)_7%,transparent),transparent_60%)]",
        )}
      />

      {/* Label row */}
      <div className="flex items-center justify-between gap-2 mb-3">
        <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-text-3">
          {label}
        </span>
        {ai && (
          <span
            className="
              inline-flex items-center gap-1
              text-[10px] font-semibold uppercase tracking-[0.05em]
              px-1.5 py-0.5 rounded-full
              bg-warning-50 text-warning-700
              ring-1 ring-warning-500/20
            "
          >
            AI
          </span>
        )}
      </div>

      {/* Value */}
      <div className="text-kpi font-bold leading-none tracking-tight tabular text-text-1 mb-2.5">
        {value}
      </div>

      {/* Delta + hint */}
      <div className="flex items-center gap-1.5 text-meta">
        {delta && (
          <span
            className={cn(
              "inline-flex items-center gap-0.5 font-medium",
              TONE_TEXT[deltaTone],
            )}
          >
            {delta}
          </span>
        )}
        {hint && (
          <span className="text-text-3">
            {delta ? <span className="text-text-3 mx-0.5">·</span> : null}
            {hint}
          </span>
        )}
      </div>

      {/* Sparkline */}
      {spark && (
        <svg
          className="absolute bottom-4 right-4 w-20 h-7"
          viewBox="0 0 64 24"
          preserveAspectRatio="none"
          aria-hidden
        >
          <defs>
            <linearGradient id="spark-fade" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%"   stopColor={sparkStroke} stopOpacity="0.25" />
              <stop offset="100%" stopColor={sparkStroke} stopOpacity="0" />
            </linearGradient>
          </defs>
          {/* area under the line */}
          <polygon
            fill="url(#spark-fade)"
            points={`0,24 ${spark} 64,24`}
          />
          <polyline
            fill="none"
            stroke={sparkStroke}
            strokeWidth={1.75}
            strokeLinecap="round"
            strokeLinejoin="round"
            points={spark}
          />
        </svg>
      )}
    </div>
  );
}
