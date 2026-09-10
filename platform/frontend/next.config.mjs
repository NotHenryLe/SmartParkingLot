/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Standalone output keeps the runtime image small: the whole app plus a
  // minimal node_modules, rather than the full dependency tree.
  output: "standalone",
  poweredByHeader: false,
};

export default nextConfig;
