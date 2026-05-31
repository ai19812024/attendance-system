"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutGrid,
  CalendarDays,
  CalendarRange,
  AlertTriangle,
  Users,
  Users2,
  LineChart,
  BarChart3,
  IdCard,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { cn } from "@/lib/cn";
import type { AuthUser, Role } from "@/lib/auth";
import { YearSwitcher } from "./year-switcher";
import { BrandMark } from "@/components/ui/brand-mark";
import {
  useTenant,
  useTodayAttendance,
  useAbsenceList,
} from "@/lib/hooks";

// Static section + item definitions. Counts live on the SAME shape but
// are filled in at render time from React Query hooks instead of being
// baked in here — the old hard-coded "10" / "3" values stayed put even
// on a brand-new install with zero students, which made the sidebar
// lie. Items keep a `countKey` so the renderer knows where to plug a
// real number in (and to skip the badge entirely when the number is 0).
type CountKey = "attendance_today" | "absences_pending";

interface NavItem {
  label: string;
  href: string;
  Icon: typeof LayoutGrid;
  roles: ReadonlyArray<Role>;
  countKey?: CountKey;
}

interface NavSection {
  label: string;
  items: NavItem[];
}

const SECTIONS: NavSection[] = [
  {
    label: "Workspace",
    items: [
      { label: "Dashboard",  href: "/dashboard",   Icon: LayoutGrid,
        roles: ["admin", "teacher"] },
      { label: "Attendance", href: "/attendance",  Icon: CalendarDays,
        roles: ["admin", "teacher"], countKey: "attendance_today" },
      { label: "Absences",   href: "/absences",    Icon: AlertTriangle,
        roles: ["admin", "teacher"], countKey: "absences_pending" },
      { label: "Students",   href: "/students",    Icon: Users,
        roles: ["admin", "teacher"] },
      { label: "Classes",    href: "/classes",     Icon: Users2,
        roles: ["admin", "teacher"] },
      { label: "Calendar",   href: "/calendar",    Icon: CalendarRange,
        roles: ["admin", "teacher"] },
    ],
  },
  {
    label: "Insights",
    items: [
      { label: "Reports",    href: "/reports",     Icon: LineChart,
        roles: ["admin", "teacher"] },
      { label: "Analytics",  href: "/analytics",   Icon: BarChart3,
        roles: ["admin"] },
    ],
  },
  {
    label: "System",
    items: [
      { label: "ID cards",   href: "/id-cards",    Icon: IdCard,
        roles: ["admin"] },
      { label: "Users",      href: "/users",       Icon: ShieldCheck,
        roles: ["admin"] },
      { label: "Settings",   href: "/settings",    Icon: Settings,
        roles: ["admin"] },
    ],
  },
];

interface SidebarProps {
  user: AuthUser;
}

export function Sidebar({ user }: SidebarProps) {
  const pathname = usePathname();
  const tenant   = useTenant();
  const schoolName = tenant.data?.name ?? "Attendance OS";
  // First letter of the school name powers the letter-mark fallback
  // until an operator uploads a logo.
  const initial = (schoolName || "A").trim().charAt(0).toUpperCase() || "A";

  // Live sidebar counters. React Query caches by key, so calling these
  // hooks here is essentially free on pages that already use the same
  // data (Dashboard, Attendance, Absences). We deliberately read only
  // the lengths — the badge never displays unless > 0, so a backend
  // that's unreachable or returns nothing simply hides the count
  // instead of leaving a mocked "10" lying about.
  const todayAttendance = useTodayAttendance();
  const pendingAbsences = useAbsenceList({ status: "requested" });
  const counts: Record<CountKey, number> = {
    attendance_today: todayAttendance.data?.rows.length ?? 0,
    absences_pending: pendingAbsences.data?.rows.length ?? 0,
  };
  return (
    <aside
      className="
        relative
        bg-surface border-r border-border-soft
        flex flex-col gap-1
        px-4 py-6
        h-screen sticky top-0 overflow-y-auto
        w-[248px] shrink-0
        hidden lg:flex
      "
    >
      {/* Top-edge brand gradient hairline — adds depth without weight. */}
      <div
        aria-hidden
        className="absolute inset-x-0 top-0 h-px
          bg-gradient-to-r from-transparent via-brand-500/60 to-transparent"
      />

      {/* Brand mark */}
      <div className="flex items-center gap-3 px-2 pb-4 mb-3 border-b border-border-soft">
        <BrandMark size={40} fallback={initial} alt={`${schoolName} logo`} />
        <div className="leading-tight min-w-0">
          <div className="text-[14px] font-semibold tracking-tight text-text-1 truncate">
            {schoolName}
          </div>
          <div className="text-[11px] text-text-3 tracking-wide uppercase">
            Admin Console
          </div>
        </div>
      </div>

      <YearSwitcher />

      <nav className="mt-3 flex flex-col gap-1" aria-label="Primary">
        {SECTIONS.map((section) => {
          // Hide entire sections when no item in them is allowed
          // for the current role.
          const visibleItems = section.items.filter((it) =>
            it.roles.includes(user.role),
          );
          if (visibleItems.length === 0) return null;

          return (
            <div key={section.label} className="mt-2">
              <div className="px-3 pt-2 pb-2 text-[10.5px] uppercase tracking-[0.10em] text-text-3 font-medium">
                {section.label}
              </div>
              {visibleItems.map((item) => {
                const active =
                  pathname === item.href ||
                  pathname.startsWith(item.href + "/");
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "group relative flex items-center gap-2.5",
                      "px-3 py-2 mx-0.5 rounded-lg",
                      "text-[13px] transition-[background-color,color,transform] duration-base ease-out",
                      active
                        ? "bg-brand-50 text-brand-700 font-medium"
                        : "text-text-2 hover:bg-surface-2 hover:text-text-1",
                    )}
                  >
                    {/* Active indicator rail */}
                    {active && (
                      <span
                        aria-hidden
                        className="
                          absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r-full
                          bg-gradient-to-b from-brand-500 to-accent-500
                        "
                      />
                    )}
                    <item.Icon
                      className={cn(
                        "h-[18px] w-[18px] shrink-0 transition-colors duration-base",
                        active
                          ? "text-brand-700"
                          : "text-text-3 group-hover:text-text-2",
                      )}
                      strokeWidth={active ? 2.25 : 1.85}
                    />
                    <span className="truncate">{item.label}</span>
                    {(() => {
                      const live = item.countKey ? counts[item.countKey] : 0;
                      // Hide the badge entirely on zero so the rail
                      // doesn't keep nudging the operator's eye toward
                      // an empty queue.
                      if (!live) return null;
                      return (
                        <span
                          aria-label={`${live} ${item.label.toLowerCase()}`}
                          className={cn(
                            "ml-auto min-w-[20px] text-center px-1.5 py-0.5",
                            "rounded-full text-[10.5px] font-semibold leading-none tabular",
                            active
                              ? "bg-brand-500 text-text-on-brand"
                              : "bg-surface-2 text-text-3 group-hover:bg-surface-3",
                          )}
                        >
                          {live > 99 ? "99+" : live}
                        </span>
                      );
                    })()}
                  </Link>
                );
              })}
            </div>
          );
        })}
      </nav>

      {/* Footer — gentle reminder + tiny build tag */}
      <div className="mt-auto pt-4">
        <div
          className="
            rounded-lg p-3 text-[11.5px] leading-snug text-text-3
            bg-surface-2 border border-border-soft
          "
        >
          <span className="block text-text-2 font-medium mb-0.5">
            Tip
          </span>
          Keep <span className="mono text-text-2">users.json</span> safe — it
          holds every admin password hash.
        </div>
      </div>
    </aside>
  );
}
