import type { NextConfig } from "next";

// Where the server-side proxy sends API calls. The browser only ever talks to this web app (same origin),
// so auth cookies stay first-party and CORS is not needed (docs/DECISIONS.md ADR-008).
// Rewrites are resolved at build time: container images are built with API_INTERNAL_URL=http://api:8000.
const apiInternalUrl = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8100";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${apiInternalUrl}/api/v1/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
