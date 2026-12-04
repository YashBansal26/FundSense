import type { NextConfig } from "next";

// The browser talks to /api/*, which Next proxies to the FastAPI backend.
const backend = process.env.BACKEND_URL ?? "http://localhost:8000";

const config: NextConfig = {
  // the Docker image sets NEXT_STANDALONE=1; locally `next start` needs the default output
  output: process.env.NEXT_STANDALONE ? "standalone" : undefined,
  agentRules: false,
  // agent answers can take a minute or more, so give the /api proxy room before it hangs up
  experimental: { agentUpgrade: false, proxyTimeout: 240_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/:path*` }];
  },
};

export default config;
