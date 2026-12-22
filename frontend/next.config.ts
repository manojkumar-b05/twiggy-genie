import type { NextConfig } from "next";

// Where the Next.js server forwards /api, /health and /mcp when the browser talks
// to the same origin (NEXT_PUBLIC_API_BASE_URL left empty). Server-side only.
const backendOrigin = (process.env.BACKEND_ORIGIN || "http://127.0.0.1:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  devIndicators: false,
  // Development only: allow the chat VM preview hosts to load HMR/dev resources.
  allowedDevOrigins: ["*.freebuff.site", "*.agent37.app"],
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${backendOrigin}/api/:path*` },
      { source: "/health", destination: `${backendOrigin}/health` },
      { source: "/mcp", destination: `${backendOrigin}/mcp` },
    ];
  },
};

export default nextConfig;
