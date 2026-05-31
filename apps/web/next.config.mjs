/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Standalone output trims node_modules to only what the server
  // actually needs, then writes a portable .next/standalone/ tree that
  // can be copied verbatim alongside `node server.js`. Cuts the
  // distributable size by ~10x and removes the need to ship the full
  // dev tree to end users.
  output: "standalone",
  // Proxy /api/* to the existing Flask backend during development so
  // the v2 frontend can call the v1 Python services without a build
  // change. Configure FLASK_ORIGIN in .env.local to override.
  async rewrites() {
    const flaskOrigin =
      process.env.FLASK_ORIGIN || "http://127.0.0.1:5000";
    return [
      {
        source: "/api/v1/:path*",
        destination: `${flaskOrigin}/api/v1/:path*`,
      },
      // Same-origin pass-through for QR PNGs and other Flask static
      // assets. Parent portal renders these inline.
      {
        source: "/static/:path*",
        destination: `${flaskOrigin}/static/:path*`,
      },
    ];
  },
};

export default nextConfig;
