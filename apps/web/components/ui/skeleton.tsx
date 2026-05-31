import { cn } from "@/lib/cn";

/**
 * Skeleton — minimal shimmer placeholder.
 *
 * Usage:
 *   <Skeleton className="h-3 w-32" />
 *   <Skeleton.Line lines={3} />
 *   <Skeleton.Card />
 *
 * Single component family so we don't sprinkle ad-hoc
 * `animate-pulse bg-surface-2` divs across pages and lose visual
 * consistency. Respects `prefers-reduced-motion` automatically via the
 * Tailwind `motion-safe:` modifier — users with the system-level
 * preference see a static neutral block instead of a shimmer.
 */

type DivProps = React.HTMLAttributes<HTMLDivElement>;

function Base({ className, ...props }: DivProps) {
  return (
    <div
      aria-hidden
      className={cn(
        "rounded-md bg-surface-2",
        "motion-safe:animate-pulse",
        className,
      )}
      {...props}
    />
  );
}

function Line({
  lines = 1, className, ...props
}: DivProps & { lines?: number }) {
  return (
    <div className="space-y-2" aria-hidden>
      {Array.from({ length: lines }).map((_, i) => (
        <Base
          key={i}
          // Last line shorter so it reads as text, not a slab.
          className={cn(
            "h-3",
            i === lines - 1 ? "w-4/6" : "w-full",
            className,
          )}
          {...props}
        />
      ))}
    </div>
  );
}

function Card({ className, ...props }: DivProps) {
  return (
    <div
      aria-hidden
      role="status"
      aria-label="Loading"
      className={cn(
        "rounded-lg border border-border-soft bg-surface p-4 space-y-3",
        className,
      )}
      {...props}
    >
      <Base className="h-4 w-1/3" />
      <Line lines={2} />
    </div>
  );
}

function Row(props: DivProps) {
  return (
    <div className="flex items-center gap-3 py-2.5" aria-hidden>
      <Base className="h-8 w-8 rounded-full" />
      <div className="flex-1 space-y-1.5">
        <Base className="h-3 w-32" />
        <Base className="h-2.5 w-44" />
      </div>
      <Base className="h-5 w-16 rounded-full" />
    </div>
  );
}

// Export as a function with attached compound members so call sites can
// use either <Skeleton /> or <Skeleton.Line lines={3} />.
type SkeletonComponent = ((props: DivProps) => JSX.Element) & {
  Line: typeof Line;
  Card: typeof Card;
  Row:  typeof Row;
};

const Component: SkeletonComponent = ((props: DivProps) => <Base {...props} />) as SkeletonComponent;
Component.Line = Line;
Component.Card = Card;
Component.Row  = Row;

export const Skeleton = Component;
