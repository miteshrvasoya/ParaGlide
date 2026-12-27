// The portal is a static site (next build writes ./out) that the Python voice server serves at
// /portal, next to its own /portal/api. In development, `npm run dev` runs on port 3100 and
// forwards /portal/api to the voice server, so sign-in cookies work as they do in production.
const dev = process.env.NODE_ENV !== "production";
const server = process.env.AIRHAIL_SERVER || "http://127.0.0.1:8780";

/** @type {import('next').NextConfig} */
export default {
  basePath: "/portal",
  trailingSlash: true,
  reactStrictMode: true,
  poweredByHeader: false,
  images: { unoptimized: true },
  ...(dev
    ? { async rewrites() { return [{ source: "/api/:path*", destination: `${server}/portal/api/:path*` }]; } }
    : { output: "export" }),
};
