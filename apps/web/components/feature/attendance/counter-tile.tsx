import { cn } from "@/lib/cn";

interface CounterTileProps {
  label: string;
  value: number;
  tone: "present" | "absent" | "late" | "unmarked";
}

const DOT_BG: Record<CounterTileProps["tone"], string> = {
  present:  "bg-success-500",
  absent:   "bg-danger-500",
  late:     "bg-warning-500",
  unmarked: "bg-text-3",
};

export function CounterTile({ label, value, tone }: CounterTileProps) {
  return (
    <button
      type="button"
      className="
        text-left
        px-4 py-3
        bg-surface border border-border rounded-md
        hover:border-border-strong
        transition-colors duration-fast ease-out
      "
    >
      <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-[0.05em] font-medium text-text-3">
        <span className={cn("h-1.5 w-1.5 rounded-full", DOT_BG[tone])} />
        {label}
      </div>
      <div className="text-[22px] font-semibold tracking-tight tabular mt-1 text-text-1">
        {value}
      </div>
    </button>
  );
}
