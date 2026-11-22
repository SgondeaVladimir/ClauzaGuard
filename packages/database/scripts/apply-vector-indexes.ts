import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { PrismaClient } from "@prisma/client";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

async function main() {
  const prisma = new PrismaClient();
  const sqlPath = path.resolve(__dirname, "../prisma/sql/vector_indexes.sql");
  const rawSql = readFileSync(sqlPath, "utf8");

  const statements = rawSql
    .split(";")
    .map((stmt) =>
      stmt
        .split("\n")
        .filter((line) => !line.trim().startsWith("--"))
        .join("\n")
        .trim(),
    )
    .filter(Boolean);

  try {
    for (const statement of statements) {
      await prisma.$executeRawUnsafe(statement);
    }
    console.log("pgvector HNSW and full-text search indexes verified/applied successfully.");
  } finally {
    await prisma.$disconnect();
  }
}

main().catch((err) => {
  console.error("Failed to apply pgvector / FTS indexes:", err);
  process.exit(1);
});
