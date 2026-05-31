"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";

/**
 * Role-aware landing.
 *   * Not signed in       → /login
 *   * Parent              → /parent
 *   * Admin / teacher     → /dashboard
 *
 * We resolve client-side so the redirect tracks the live session
 * rather than just the cookie's existence.
 */
export default function Root() {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    router.replace(user.role === "parent" ? "/parent" : "/dashboard");
  }, [user, loading, router]);

  return (
    <div className="min-h-screen grid place-items-center bg-bg">
      <div className="text-meta text-text-3">Loading…</div>
    </div>
  );
}
