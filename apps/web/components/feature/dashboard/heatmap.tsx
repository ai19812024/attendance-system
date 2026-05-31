import { cn } from "@/lib/cn";

type Level = 0 | 1 | 2 | 3 | 4;

interface Cell {
  level: Level;
  missed?: boolean;
}

interface HeatmapProps {
  cells: Cell[];
  /** Days per row. */
  columns?: number;
}

const LEVEL_BG: Record<Level, string> = {
  0: "bg-surface-2",
  1: "bg-[#D7E5FF]",
  2: "bg-[#A8C2FF]",
  3: "bg-[#6E92FF]",
  4: "bg-brand-500",
};

export function Heatmap({ cells, columns = 30 }: HeatmapProps) {
  return (
    <div>
      <div
        className="grid gap-[3px]"
        style={{
          gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
        }}
      >
        {cells.map((cell, i) => (
          <div
            key={i}
            title={`Day ${i + 1}${cell.missed ? " — missed" : ""}`}
            className={cn(
              "aspect-square rounded-[3px] transition-transform duration-fast ease-out",
              cell.missed ? "bg-[#FDDADA]" : LEVEL_BG[cell.level],
              "hover:scale-[1.3] hover:z-10",
            )}
          />
        ))}
      </div>
      <div className="flex items-center justify-end gap-1.5 mt-3 text-[11px] text-text-3">
        <span>Less</span>
        <span className="w-2.5 h-2.5 rounded-sm bg-surface-2" />
        <span className="w-2.5 h-2.5 rounded-sm bg-[#D7E5FF]" />
        <span className="w-2.5 h-2.5 rounded-sm bg-[#A8C2FF]" />
        <span className="w-2.5 h-2.5 rounded-sm bg-[#6E92FF]" />
        <span className="w-2.5 h-2.5 rounded-sm bg-brand-500" />
        <span>More</span>
      </div>
    </div>
  );
}
