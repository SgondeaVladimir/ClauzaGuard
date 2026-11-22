import fs from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Load monorepo root .env so there is a single .env file to manage
const rootEnvPath = path.resolve(process.cwd(), "../../.env");
if (fs.existsSync(rootEnvPath) && typeof process.loadEnvFile === "function") {
  try {
    process.loadEnvFile(rootEnvPath);
  } catch {
    // Ignore if already loaded or unsupported format
  }
}

const nextConfig: NextConfig = {
  transpilePackages: ["@clauzaguard/shared", "@clauzaguard/database"],
  serverExternalPackages: ["@prisma/client", "prisma", "better-auth"],
  webpack: (config) => {
    config.resolve.alias.canvas = false;
    return config;
  },
};

export default nextConfig;
