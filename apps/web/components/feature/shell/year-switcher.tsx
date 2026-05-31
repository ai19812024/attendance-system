"use client";

import { ChevronDown } from "lucide-react";
import { useTenant } from "@/lib/hooks";

/**
 * Persistent tenant + academic-year selector pinned to the top of the
 * sidebar. Always visible because every read/write in this product is
 * year-scoped — losing track of which year you're editing is the most
 * dangerous failure mode the design tries to prevent.
 *
 * v3.6 — reads /api/v1/tenant instead of the mock constant so the
 * school name reflects whatever the operator typed on /settings, and
 * the academic year tracks the active workbook. Falls back to a soft
 * "Set school name" hint when the Settings sheet has no SchoolName.
 */
export function YearSwitcher() {
  const tenant = useTenant();

  // Empty during initial fetch; useQuery will trigger a re-render once
  // /api/v1/tenant responds. The skeleton avoids a blank pill flash.
  const loading = tenant.isLoading && !tenant.data;
  const name    = tenant.data?.name?.trim()         || "";
  const ay      = tenant.data?.academicYear?.trim() || "";

  return (
    <button
      type="button"
      className="
        w-full text-left
        bg-surface-2 border border-border rounded-md
        px-3 py-2.5
        flex items-start justify-between gap-2
        hover:border-border-strong
        transition-colors duration-fast ease-out
        focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/25
      "
      onClick={() => {
        // wired in v2.0 — opens a Combobox with tenant + year list
      }}
      aria-label={
        name
          ? `Tenant ${name}${ay ? `, academic year ${ay}` : ""}`
          : "Tenant — no school name set"
      }
    >
      <div className="min-w-0">
        {loading ? (
          <>
            <div className="h-3.5 w-28 bg-surface-3/70 rounded animate-pulse" />
            <div className="h-3 w-16 bg-surface-3/50 rounded mt-1.5 animate-pulse" />
          </>
        ) : (
          <>
            <div className="text-[13px] font-semibold truncate text-text-1">
              {name || (
                <span className="text-text-3 italic font-normal">
                  Set school name…
                </span>
              )}
            </div>
            {ay && (
              <div className="text-[12px] text-text-3 mt-0.5">
                AY {ay}
              </div>
            )}
          </>
        )}
      </div>
      <ChevronDown
        className="h-3.5 w-3.5 text-text-3 mt-0.5 shrink-0"
        aria-hidden
      />
    </button>
  );
}
