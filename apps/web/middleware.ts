import { NextResponse, type NextRequest } from "next/server";

/**
 * Edge middleware — cheap pre-flight redirect to /login when there's
 * no Flask session cookie. We can't validate the cookie at the edge
 * (it's signed by Flask's SECRET_KEY which isn't available here), so
 * the (admin) layout does a second-pass client check via /auth/me.
 * Together: middleware blocks the unauthenticated 99% case fast,
 * client check catches stale / forged cookies.
 */

const PROTECTED_PATHS = [
  "/dashboard", "/attendance", "/students", "/reports", "/classes",
  "/absences", "/analytics", "/id-cards", "/settings", "/calendar",
  "/parent",
];

const PUBLIC_PATHS = ["/login"];

export function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;

  // Never gate API routes — Flask returns 401 + the JSON envelope
  // when authentication is missing. Same for Next's own assets.
  if (
    pathname.startsWith("/api/") ||
    pathname.startsWith("/_next/") ||
    pathname.startsWith("/static/") ||
    pathname === "/favicon.ico" ||
    pathname === "/manifest.json" ||
    pathname === "/sw.js"
  ) {
    return NextResponse.next();
  }

  const isProtected = PROTECTED_PATHS.some(
    (p) => pathname === p || pathname.startsWith(p + "/"),
  );
  if (!isProtected) return NextResponse.next();

  if (PUBLIC_PATHS.includes(pathname)) return NextResponse.next();

  // Flask's default session cookie is named "session".
  const hasSession = !!req.cookies.get("session");
  if (hasSession) return NextResponse.next();

  const url = req.nextUrl.clone();
  url.pathname = "/login";
  url.searchParams.set("next", pathname);
  return NextResponse.redirect(url);
}

export const config = {
  matcher: [
    // Run on everything except static assets — the function above
    // does the per-path decision.
    "/((?!_next/static|_next/image|favicon\\.ico).*)",
  ],
};
