/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Dibutuhkan agar frontend bisa dibungkus jadi .app (server mandiri di .next/standalone).
  output: "standalone",
};
export default nextConfig;
