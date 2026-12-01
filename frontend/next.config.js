/** @type {import('next').NextConfig} */
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

// Content-Security-Policy. It starts in REPORT-ONLY mode: the browser lists anything it WOULD block in the console (F12) but blocks nothing.
// After a full click-through shows no violations, set CSP_ENFORCE=1 on the frontend to turn it on.
const isDev = process.env.NODE_ENV !== "production";
const apiOrigin = (() => { try { return new URL(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").origin; } catch { return "http://localhost:8000"; } })();
const csp = [
  "default-src 'self'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'", "object-src 'none'",
  "img-src 'self' blob: data:", "font-src 'self' data:", "style-src 'self' 'unsafe-inline'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  `connect-src 'self' ${apiOrigin}`,
].join("; ");
securityHeaders.push({ key: process.env.CSP_ENFORCE === "1" ? "Content-Security-Policy" : "Content-Security-Policy-Report-Only", value: csp });

const nextConfig = {
  images: { unoptimized: true },   // the app never uses next/image; this closes the /_next/image processing endpoint
  reactStrictMode: true,
  poweredByHeader: false,
  devIndicators: false,
  async headers() {
    return [{ source: "/(.*)", headers: securityHeaders }];
  },
};

module.exports = nextConfig;
