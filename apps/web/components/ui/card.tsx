import { forwardRef, type HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

/**
 * Card — v3.2 "Elegant & Rich"
 *
 * Variants:
 *   default   surface card with the soft 1-px ring + ambient shadow.
 *   elevated  for above-the-fold KPI tiles: stronger shadow, hover lift.
 *   muted     calmer surface for secondary content (legacy-links cards).
 *   accent    gradient-rim card used for hero / promo blocks.
 *
 * All variants honour reduced-motion (the .lift utility opts out).
 */
type CardVariant = "default" | "elevated" | "muted" | "accent";

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  variant?: CardVariant;
  /** Adds the soft hover-lift effect (translate + bigger shadow). */
  interactive?: boolean;
}

const VARIANT_CLASSES: Record<CardVariant, string> = {
  default:
    "bg-surface border border-border rounded-lg shadow-e1 ring-1 ring-black/[0.02]",
  elevated:
    "bg-surface border border-border-soft rounded-xl shadow-e2 ring-1 ring-black/[0.02]",
  muted:
    "bg-surface-2 border border-border rounded-lg",
  accent:
    "gradient-ring bg-surface rounded-xl shadow-e2",
};

export const Card = forwardRef<HTMLDivElement, CardProps>(
  ({ className, variant = "default", interactive, ...props }, ref) => (
    <div
      ref={ref}
      className={cn(
        VARIANT_CLASSES[variant],
        interactive && "lift cursor-pointer",
        className,
      )}
      {...props}
    />
  ),
);
Card.displayName = "Card";

export const CardHeader = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref}
      className={cn(
        "flex items-start justify-between gap-4 px-6 pt-5",
        className,
      )}
      {...props}
    />
  ),
);
CardHeader.displayName = "CardHeader";

export const CardTitle = forwardRef<
  HTMLHeadingElement,
  HTMLAttributes<HTMLHeadingElement>
>(({ className, ...props }, ref) => (
  <h3
    ref={ref}
    className={cn(
      "text-h3 font-semibold text-text-1 m-0 tracking-tight",
      className,
    )}
    {...props}
  />
));
CardTitle.displayName = "CardTitle";

export const CardSub = forwardRef<
  HTMLParagraphElement,
  HTMLAttributes<HTMLParagraphElement>
>(({ className, ...props }, ref) => (
  <p
    ref={ref}
    className={cn("text-[12.5px] text-text-3 m-0 mt-1 leading-snug", className)}
    {...props}
  />
));
CardSub.displayName = "CardSub";

export const CardBody = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div ref={ref} className={cn("p-6", className)} {...props} />
  ),
);
CardBody.displayName = "CardBody";

/** Optional footer with a subtle top border to separate actions. */
export const CardFooter = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref}
      className={cn(
        "px-6 py-3.5 border-t border-border-soft flex items-center justify-end gap-2",
        className,
      )}
      {...props}
    />
  ),
);
CardFooter.displayName = "CardFooter";
