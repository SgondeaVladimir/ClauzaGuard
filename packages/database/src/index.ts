import { PrismaClient } from "@prisma/client";

const globalForPrisma = globalThis as unknown as {
  __clauzaguardPrisma?: PrismaClient;
};

export const prisma =
  globalForPrisma.__clauzaguardPrisma ??
  new PrismaClient({
    log: process.env.NODE_ENV === "development" ? ["error", "warn"] : ["error"],
  });

if (process.env.NODE_ENV !== "production") {
  globalForPrisma.__clauzaguardPrisma = prisma;
}

export * from "@prisma/client";
