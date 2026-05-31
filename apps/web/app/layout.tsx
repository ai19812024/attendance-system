import type { Metadata, Viewport } from "next";
import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "Attendance OS",
  description:
    "Modern school attendance + absence management — see ATTENDANCE_OS_DESIGN.md for the full spec.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#FAFAF7" },
    { media: "(prefers-color-scheme: dark)",  color: "#0B0D11" },
  ],
  width: "device-width",
  initialScale: 1,
  maximumScale: 5,
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          rel="preconnect"
          href="https://fonts.gstatic.com"
          crossOrigin=""
        />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500&display=swap"
        />
        <link rel="manifest" href="/manifest.json" />
        <link rel="icon" type="image/svg+xml" href="/icon-192.svg" />
        <meta name="apple-mobile-web-app-capable" content="yes" />
        <meta name="mobile-web-app-capable" content="yes" />
      </head>
      {/*
        suppressHydrationWarning: browser extensions (Grammarly, 1Password,
        Edge read-aloud, Brave, etc.) inject attributes on <body> after the
        server response is rendered. Without this flag, React reports a
        hydration mismatch and aborts hydrating the subtree — which in
        turn causes downstream client components (e.g. the login LeftRail)
        to never run their useEffect probes. The flag is scoped to the
        body element, so legitimate mismatches in our own components are
        still surfaced.
      */}
      <body
        className="font-sans antialiased bg-bg text-text-1"
        suppressHydrationWarning
      >
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
