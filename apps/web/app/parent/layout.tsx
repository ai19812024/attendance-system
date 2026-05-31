"use client";

import { useEffect } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Home, FilePlus2, History, QrCode, LogOut } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/cn";

/**
 * Mobile-first parent shell. No sidebar; bottom tab bar instead.
 * Gates on `role === "parent"`. Other roles bounce to /dashboard.
 */
export default function ParentLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const { user, loading } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    if (user.role !== "parent") {
      router.replace("/dashboard");
    }
  }, [user, loading, pathname, router]);

  if (loading || !user || user.role !== "parent") {
    return (
      <div className="min-h-screen grid place-items-center bg-bg">
        <div className="text-meta text-text-3">Loading…</div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-bg flex flex-col max-w-md mx-auto">
      <TopBar />
      <main className="flex-1 px-5 pt-5 pb-24">{children}</main>
      <BottomTabs pathname={pathname} />
    </div>
  );
}

function TopBar() {
  const { user, signOut } = useAuth();
  const router = useRouter();
  return (
    <header className="sticky top-0 z-10 bg-surface border-b border-border px-5 py-3 flex items-center justify-between">
      <div className="flex items-center gap-2.5">
        <div className="h-7 w-7 rounded-lg bg-text-1 text-white grid place-items-center text-[13px] font-bold">
          A
        </div>
        <div className="text-[14px] font-semibold tracking-tight">
          Attendance OS
        </div>
      </div>
      <button
        type="button"
        onClick={async () => {
          await signOut();
          router.replace("/login");
        }}
        className="flex items-center gap-2 pl-1 pr-2 py-1 rounded-md hover:bg-surface-2 transition-colors duration-fast ease-out"
        aria-label="Sign out"
      >
        <Avatar initials={user?.initials || "·"} size="md" />
        <LogOut className="h-3.5 w-3.5 text-text-3" />
      </button>
    </header>
  );
}

const TABS: Array<{ href: string; label: string; Icon: typeof Home }> = [
  { href: "/parent",         label: "Home",    Icon: Home },
  { href: "/parent/leave",   label: "Leave",   Icon: FilePlus2 },
  { href: "/parent/history", label: "History", Icon: History },
  { href: "/parent/qr",      label: "QR",      Icon: QrCode },
];

function BottomTabs({ pathname }: { pathname: string }) {
  return (
    <nav
      aria-label="Primary"
      className="
        fixed bottom-0 left-1/2 -translate-x-1/2
        w-full max-w-md
        bg-surface border-t border-border
        grid grid-cols-4
        z-10
      "
    >
      {TABS.map((t) => {
        const isHome = t.href === "/parent";
        const isActive = isHome
          ? pathname === "/parent"
          : pathname === t.href || pathname.startsWith(t.href + "/");
        return (
          <Link
            key={t.href}
            href={t.href}
            className={cn(
              "flex flex-col items-center gap-1 py-2.5 text-[11px] font-medium",
              "transition-colors duration-fast ease-out",
              isActive ? "text-brand-700" : "text-text-3 hover:text-text-1",
            )}
          >
            <t.Icon
              className={cn(
                "h-5 w-5",
                isActive ? "text-brand-500" : "text-text-3",
              )}
            />
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}
