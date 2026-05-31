"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Search, Bell, ChevronRight, ChevronDown, LogOut } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import type { AuthUser } from "@/lib/auth";
import { logout } from "@/lib/auth";
import { useTenant } from "@/lib/hooks";

const ROUTE_TITLES: Record<string, string> = {
  "/dashboard":  "Dashboard",
  "/attendance": "Attendance",
  "/absences":   "Absences",
  "/students":   "Students",
  "/classes":    "Classes",
  "/reports":    "Reports",
  "/analytics":  "Analytics",
  "/id-cards":   "ID cards",
  "/settings":   "Settings",
};

function currentTitle(pathname: string): string {
  const keys = Object.keys(ROUTE_TITLES).sort((a, b) => b.length - a.length);
  for (const k of keys) {
    if (pathname === k || pathname.startsWith(k + "/")) return ROUTE_TITLES[k];
  }
  return "Home";
}

interface TopbarProps {
  user: AuthUser;
}

export function Topbar({ user }: TopbarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const title = currentTitle(pathname);
  const tenant = useTenant();
  // School name is editable via Settings → Excel Settings sheet.
  // Show a neutral placeholder until /api/v1/tenant resolves so a stale
  // hard-coded brand never flashes.
  const schoolName = tenant.data?.name ?? "School";

  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  // Close the menu on outside click / Escape.
  useEffect(() => {
    if (!menuOpen) return;
    function onClick(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setMenuOpen(false);
    }
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  async function onSignOut() {
    // logout() now swallows the expected 401/403 paths internally. Any
    // error that escapes here is a real failure (network down, 500),
    // but we still want to land on /login — leaving the user stranded
    // in the admin shell after Sign Out is the worst possible UX. So
    // we catch + log instead of rethrowing.
    try {
      await logout();
    } catch (err) {
      console.warn("[topbar] logout failed but proceeding to /login:", err);
    }
    router.replace("/login");
  }

  return (
    <header
      className="
        h-16 glass border-b border-border-soft
        flex items-center gap-4 px-6
        sticky top-0 z-10
      "
    >
      <nav
        aria-label="Breadcrumb"
        className="flex items-center gap-1.5 text-meta"
      >
        <span className="text-text-3 truncate max-w-[180px]">{schoolName}</span>
        <ChevronRight className="h-3 w-3 text-text-3" />
        <span className="text-text-1 font-medium">{title}</span>
      </nav>

      <button
        type="button"
        aria-label="Open command palette"
        className="
          group
          flex-1 max-w-[520px] mx-auto
          flex items-center gap-2.5
          px-3.5 py-2
          bg-surface-2/80 border border-border-soft rounded-lg
          text-meta text-text-3
          hover:border-border-strong hover:bg-surface-2
          transition-[border-color,background-color] duration-base ease-out
        "
      >
        <Search className="h-3.5 w-3.5 text-text-3 group-hover:text-text-2" />
        <span className="truncate">Search students, classes, anything…</span>
        <kbd
          className="
            ml-auto font-mono text-[10.5px]
            px-1.5 py-0.5 rounded-md
            bg-surface border border-border-soft text-text-3
            shadow-ring
          "
        >
          ⌘K
        </kbd>
      </button>

      <div className="ml-auto flex items-center gap-2">
        <button
          type="button"
          aria-label="Notifications"
          className="
            relative h-9 w-9 grid place-items-center rounded-lg
            text-text-2 hover:bg-surface-2 hover:text-text-1
            transition-colors duration-base ease-out
          "
        >
          <Bell className="h-[18px] w-[18px]" strokeWidth={1.85} />
          <span
            aria-hidden
            className="
              absolute top-1.5 right-1.5
              h-2 w-2 rounded-full
              bg-gradient-to-br from-danger-500 to-warning-500
              ring-2 ring-surface
            "
          />
        </button>

        <div ref={menuRef} className="relative">
          <button
            type="button"
            onClick={() => setMenuOpen((v) => !v)}
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            className="
              flex items-center gap-2.5
              pl-1.5 pr-3 py-1 rounded-lg
              border border-transparent
              hover:bg-surface-2 hover:border-border-soft
              transition-[background-color,border-color] duration-base ease-out
            "
          >
            <Avatar initials={user.initials} size="md" />
            <span className="text-[13px] font-medium text-text-1">{user.name}</span>
            <ChevronDown className="h-3 w-3 text-text-3" />
          </button>

          {menuOpen && (
            <div
              role="menu"
              className="
                absolute right-0 top-full mt-1
                min-w-[200px]
                bg-surface border border-border rounded-md shadow-e2
                py-1
                animate-in fade-in duration-fast
              "
            >
              <div className="px-3 py-2 border-b border-border">
                <div className="text-[13px] font-medium truncate">
                  {user.name}
                </div>
                <div className="text-[12px] text-text-3 truncate">
                  {user.email}
                </div>
                <div className="text-[11px] text-text-3 mt-0.5 uppercase tracking-[0.05em]">
                  {user.role}
                </div>
              </div>
              <button
                type="button"
                role="menuitem"
                onClick={onSignOut}
                className="
                  w-full text-left px-3 py-2
                  text-[13px] text-text-2
                  hover:bg-surface-2 hover:text-text-1
                  flex items-center gap-2
                  transition-colors duration-fast ease-out
                "
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign out
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
