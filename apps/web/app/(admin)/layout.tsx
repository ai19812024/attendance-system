"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Sidebar } from "@/components/feature/shell/sidebar";
import { Topbar } from "@/components/feature/shell/topbar";
import { useAuth } from "@/lib/auth";

/**
 * Shell wrapper for the admin/teacher routes. Client component so we
 * can gate on the live session via useAuth(); the (parent) shell will
 * live under app/(parent)/ later with its own layout + role check.
 *
 * Middleware (apps/web/middleware.ts) has already redirected when the
 * Flask session cookie is missing — this gate catches stale cookies
 * (e.g. user logged out via another tab) and forwards to /login.
 */
export default function AdminLayout({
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
    // Parents don't belong on the admin shell — bounce to their portal.
    if (user.role === "parent") {
      router.replace("/parent");
    }
  }, [user, loading, pathname, router]);

  if (loading || !user || user.role === "parent") {
    return (
      <div className="min-h-screen grid place-items-center bg-bg">
        <div className="text-meta text-text-3">Loading…</div>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[240px_1fr] min-h-screen">
      <Sidebar user={user} />
      <div className="min-w-0">
        <Topbar user={user} />
        <main className="max-w-[1280px] mx-auto px-6 lg:px-8 pt-8 pb-20">
          {children}
        </main>
      </div>
    </div>
  );
}
