"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, clearCsrfCache, getCsrfToken } from "./api";

export type Role = "admin" | "teacher" | "parent" | "student";

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  initials: string;
  role: Role;
  must_change_password: boolean;
}

interface MeResponse {
  user: AuthUser;
}

async function jsonFetch<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const r = await fetch(`/api/v1${path}`, {
    credentials: "same-origin",
    headers: { Accept: "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (r.ok) return (await r.json()) as T;
  let code = "http_error";
  let message = `${r.status} ${r.statusText}`;
  try {
    const body = await r.json();
    if (body?.error?.code) code = body.error.code;
    if (body?.error?.message) message = body.error.message;
  } catch {
    /* not json */
  }
  throw new ApiError(code, message, r.status);
}

/**
 * Submit credentials, set the server-side session cookie, return the
 * authenticated user. Throws ApiError on bad creds.
 */
export async function login(
  email: string,
  password: string,
): Promise<AuthUser> {
  const csrf = await getCsrfToken();
  const r = await jsonFetch<MeResponse>("/auth/login", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrf,
    },
    body: JSON.stringify({ email, password }),
  });
  // Server rotates the CSRF token after login — drop the cache so
  // the next POST fetches a fresh one.
  clearCsrfCache();
  return r.user;
}

export async function logout(): Promise<void> {
  // Logout is a "best effort" client-side action. If the server says
  // we're already signed out (401 "Sign in to continue.") or the CSRF
  // token has rotated since this tab loaded (403), we still want to
  // clear local state and redirect to /login without throwing — the
  // user clicked Sign Out, so propagating an error would surface a
  // confusing runtime error in the Next.js dev overlay (and in prod,
  // a silent failure).
  //
  // We DO want to surface unexpected errors (e.g. network down, 500)
  // so callers can react — those are re-thrown.
  try {
    const csrf = await getCsrfToken().catch(() => "");
    await jsonFetch<{ ok: boolean }>("/auth/logout", {
      method: "POST",
      headers: csrf ? { "X-CSRF-Token": csrf } : {},
    });
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
      // Already logged out, or CSRF token mismatch — treat as success
      // since the desired end state (no session) is achieved.
      return;
    }
    throw err;
  } finally {
    // Token is rotated server-side regardless of outcome.
    clearCsrfCache();
  }
}

export async function fetchMe(): Promise<AuthUser | null> {
  try {
    const r = await jsonFetch<MeResponse>("/auth/me");
    return r.user;
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return null;
    throw err;
  }
}

/**
 * Hook that resolves the current user once per mount + exposes
 * sign-in / sign-out actions. Components that need user info should
 * use this rather than calling fetchMe themselves so loading state
 * is consistent everywhere.
 */
export function useAuth() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const u = await fetchMe();
        if (!cancelled) setUser(u);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const u = await login(email, password);
    setUser(u);
    return u;
  }, []);

  const signOut = useCallback(async () => {
    try {
      await logout();
    } finally {
      setUser(null);
    }
  }, []);

  return { user, loading, signIn, signOut };
}
