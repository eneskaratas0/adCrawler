import type { NextConfig } from "next";

// FastAPI (crawler/api.py) adresi. Tarayıcı yalnızca /api/* görür: istekler aynı kökenden
// gider, CORS gerekmez ve passkey oturum çerezi (adım 4) first-party kalır.
const API_ORIGIN = process.env.ADVCRAWLER_API_ORIGIN ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_ORIGIN}/api/:path*` }];
  },
};

export default nextConfig;
