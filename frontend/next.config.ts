import type { NextConfig } from "next";

// The browser talks to the backend through this same origin (/api/*), so the refresh-token cookie
// stays first-party, SameSite=Strict and HttpOnly. In production a reverse proxy (deploy/Caddyfile)
// routes /api and /ws directly to the backend; the rewrite below is used by `next dev`/`next start`.
const backend = process.env.BACKEND_INTERNAL_URL ?? "http://127.0.0.1:8000";

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${backend}/api/:path*` },
      { source: "/ws/:path*", destination: `${backend}/ws/:path*` },
    ];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
