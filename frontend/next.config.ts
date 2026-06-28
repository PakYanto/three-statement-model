import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "export",
  // Next.js 16 blocks cross-origin requests to dev resources by default.
  // Allow 127.0.0.1 and localhost on any port so the local backend (8000) and
  // frontend dev server (3000-3003) can talk to each other during development.
  allowedDevOrigins: ["127.0.0.1", "localhost", "0.0.0.0"],
};

export default nextConfig;
