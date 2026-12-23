import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: false,
  productionBrowserSourceMaps: false,
  transpilePackages: [
    'h3-js',
    'recharts' 
  ],
};

export default nextConfig;