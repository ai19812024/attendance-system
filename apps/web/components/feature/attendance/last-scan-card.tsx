import { Badge } from "@/components/ui/badge";
import type { ScanResult } from "@/lib/api";

interface LastScanCardProps {
  scan: ScanResult;
}

const SHORTCUTS: Array<{ key: string; label: string }> = [
  { key: "P", label: "Mark Present" },
  { key: "A", label: "Mark Absent" },
  { key: "L", label: "Mark Late" },
  { key: "E", label: "Mark Excused" },
];

/**
 * Right-rail card showing the student just scanned. The photo zone
 * uses a spring entrance to draw the eye without delaying input —
 * teachers can keep scanning regardless of the animation state.
 */
export function LastScanCard({ scan }: LastScanCardProps) {
  const s = scan.student;
  if (!s) {
    return (
      <div className="bg-surface-2 border border-border rounded-md p-4">
        <div className="text-meta text-text-3">
          Scan a student to begin.
        </div>
      </div>
    );
  }
  const initials = s.Name.split(" ")
    .map((w) => w[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  return (
    <div className="bg-surface-2 border border-border rounded-md p-4 flex flex-col gap-3">
      <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-text-3">
        Last scanned
      </div>

      <div
        className="
          w-full aspect-square rounded-md
          grid place-items-center
          bg-gradient-to-br from-[#E8EBF0] to-[#D5DBE5]
          text-text-3 text-[32px] font-semibold tracking-tight
          motion-safe:[animation:pop_260ms_cubic-bezier(0.34,1.56,0.64,1)]
        "
        aria-label={`Photo placeholder for ${s.Name}`}
      >
        {initials}
      </div>

      <h2 className="text-h2 font-semibold text-text-1 m-0">{s.Name}</h2>
      <div className="text-meta text-text-3">
        Class {s.Class} · <span className="mono">{s.StudentID}</span>
        {s.Age != null && <> · Age {s.Age}</>}
      </div>

      <Badge tone="present" showDot>
        Present · <span className="mono tabular">{scan.time}</span>
      </Badge>

      <div className="pt-3 border-t border-border">
        <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-text-3 mb-2">
          Quick actions
        </div>
        <div className="grid grid-cols-2 gap-2">
          {SHORTCUTS.map((sc) => (
            <div
              key={sc.key}
              className="
                flex items-center gap-2
                text-[12px] text-text-3
                px-2 py-1.5 rounded-sm
                bg-surface border border-border
              "
            >
              <kbd
                className="
                  font-mono text-[10px] font-semibold
                  px-1.5 py-0.5 rounded
                  bg-surface-2 border border-border text-text-1
                "
              >
                {sc.key}
              </kbd>
              {sc.label}
            </div>
          ))}
        </div>
      </div>

      <style>{`
        @keyframes pop {
          0%   { transform: scale(0.92); opacity: 0; }
          100% { transform: scale(1); opacity: 1; }
        }
      `}</style>
    </div>
  );
}
