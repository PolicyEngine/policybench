import type { NextConfig } from "next";

// Note URLs that moved. The BBCE note, first published September 23, was
// republished as of October 5 on release dashboard-data-20260930; its old URL
// stays a permanent link to it.
export const noteRedirects = [
  {
    source: "/notes/2026-09-23-five-snap-households-bbce",
    destination: "/notes/2026-10-05-five-snap-households-bbce",
    permanent: true,
  },
];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Test files stay out of the build's type check: next build checks them
  // too from 16.5 on.
  typescript: { tsconfigPath: "tsconfig.build.json" },
  // Only the browser loads an older board version's data. Left in, each file adds
  // about 30 MB to the server functions, and Vercel's limit for one is 150 MB.
  outputFileTracingExcludes: {
    "/*": [".next/server/chunks/ssr/*data-summary_1_*"],
  },
  async redirects() {
    return noteRedirects;
  },
};

export default nextConfig;
