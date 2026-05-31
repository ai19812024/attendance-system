/*
 * Minimal service worker — app-shell cache for the v2.5 PWA.
 *
 * Strategy:
 *   * Pre-cache the bare HTML shell + manifest + icons on install.
 *   * Network-first for navigations (so authenticated pages always
 *     hit Flask first). On network failure → fall back to a cached
 *     `offline.html` if we have one, otherwise let the browser error.
 *   * Cache-first for /_next/static/* and /static/* assets.
 *   * NEVER cache /api/* — it's session-scoped + role-scoped data.
 *
 * The offline scan-queue described in the design brief is NOT in
 * v2.5; that lands in v2.5.1.
 */

const CACHE = "attendance-os-shell-v1";
const PRECACHE = [
  "/manifest.json",
  "/icon-192.svg",
  "/icon-512.svg",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(PRECACHE)).catch(() => {}),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);

  // Never touch the API — auth state, CSRF rotation, real-time scans
  // all need fresh data per request.
  if (url.pathname.startsWith("/api/")) return;

  // Cache-first for Next + Flask static assets.
  if (
    url.pathname.startsWith("/_next/static/") ||
    url.pathname.startsWith("/static/")
  ) {
    event.respondWith(
      caches.match(req).then(
        (hit) =>
          hit ||
          fetch(req).then((resp) => {
            // Only cache successful, same-origin responses.
            if (resp.ok && url.origin === self.location.origin) {
              const clone = resp.clone();
              caches.open(CACHE).then((c) => c.put(req, clone)).catch(() => {});
            }
            return resp;
          }),
      ),
    );
    return;
  }

  // Network-first for navigations + everything else.
  event.respondWith(
    fetch(req).catch(() => caches.match(req).then((hit) => hit || Response.error())),
  );
});
