import type { NextConfig } from "next";

// FastAPI (crawler/api.py) adresi. Tarayıcı yalnızca /api/* görür: istekler aynı kökenden
// gider, CORS gerekmez ve passkey oturum çerezi (adım 4) first-party kalır.
const API_ORIGIN = process.env.ADVCRAWLER_API_ORIGIN ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // Uçtan uca testler kendi build'ini ayrı klasöre yazar (NEXT_DIST_DIR=.next-e2e): API adresi
  // build'e gömüldüğünden, yereldeki .next'i test portuna bağlamasın.
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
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
