import { type HTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/cn";

const badgeVariants = cva(
  // Soft pill with a 1-px inset ring — adds depth without colour shift.
  [
    "inline-flex items-center gap-1.5",
    "px-2 py-0.5 rounded-full",
    "text-[11px] font-semibold leading-tight",
    "ring-1 ring-inset",
  ].join(" "),
  {
    variants: {
      tone: {
        neutral:  "bg-surface-2 text-text-2     ring-border",
        present:  "bg-success-50 text-success-700 ring-success-500/20",
        absent:   "bg-danger-50  text-danger-700  ring-danger-500/20",
        late:     "bg-warning-50 text-warning-700 ring-warning-500/20",
        excused:  "bg-info-50    text-info-700    ring-info-500/20",
        pending:  "bg-warning-50 text-warning-700 ring-warning-500/20",
        approved: "bg-success-50 text-success-700 ring-success-500/20",
        brand:    "bg-brand-50   text-brand-700   ring-brand-500/25",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {
  /** When true, renders a small coloured dot before the label */
  showDot?: boolean;
}

const dotColor: Record<string, string> = {
  present:  "bg-success-500",
  absent:   "bg-danger-500",
  late:     "bg-warning-500",
  excused:  "bg-info-500",
  pending:  "bg-warning-500",
  approved: "bg-success-500",
  brand:    "bg-brand-500",
  neutral:  "bg-text-3",
};

export function Badge({
  tone = "neutral",
  showDot,
  className,
  children,
  ...props
}: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ tone }), className)} {...props}>
      {showDot && (
        <span
          className={cn(
            "w-1.5 h-1.5 rounded-full",
            dotColor[tone ?? "neutral"],
          )}
        />
      )}
      {children}
    </span>
  );
}
