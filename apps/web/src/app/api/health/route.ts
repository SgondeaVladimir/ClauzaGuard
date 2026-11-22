import { NextResponse } from "next/server";
import type { HealthResponse } from "@clauzaguard/shared";
import { prisma } from "@/lib/prisma";
import { checkMlHealth } from "@/lib/ml-client";

export const dynamic = "force-dynamic";

export async function GET() {
  const pgStart = Date.now();
  let postgresCheck: HealthResponse["services"]["postgres"] = {
    status: "error",
    latencyMs: 0,
  };
  let pgvectorCheck: HealthResponse["services"]["pgvector"] = {
    status: "error",
    latencyMs: 0,
  };

  try {
    await prisma.$queryRaw`SELECT 1`;
    postgresCheck = {
      status: "ok",
      latencyMs: Date.now() - pgStart,
      details: "Connected to PostgreSQL",
    };

    const vecStart = Date.now();
    const extRows = await prisma.$queryRaw<Array<{ extversion: string }>>`
      SELECT extversion FROM pg_extension WHERE extname = 'vector'
    `;
    if (extRows.length > 0) {
      pgvectorCheck = {
        status: "ok",
        latencyMs: Date.now() - vecStart,
        details: `pgvector v${extRows[0].extversion} enabled`,
      };
    } else {
      pgvectorCheck = {
        status: "error",
        latencyMs: Date.now() - vecStart,
        details: "pgvector extension is not enabled yet",
      };
    }
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Database connection failed";
    postgresCheck = {
      status: "error",
      latencyMs: Date.now() - pgStart,
      details: message,
    };
    pgvectorCheck = {
      status: "error",
      latencyMs: 0,
      details: "Skipped because PostgreSQL is unreachable",
    };
  }

  const mlResult = await checkMlHealth();
  const mlEngineCheck: HealthResponse["services"]["mlEngine"] = {
    status: mlResult.ok ? "ok" : "error",
    latencyMs: mlResult.latencyMs,
    details: mlResult.ok
      ? `FastAPI ML Engine v${mlResult.version ?? "0.1.0"} ready`
      : (mlResult.error ?? "ML Engine unreachable"),
  };

  const allHealthy =
    postgresCheck.status === "ok" &&
    pgvectorCheck.status === "ok" &&
    mlEngineCheck.status === "ok";

  const body: HealthResponse = {
    status: allHealthy ? "ok" : "degraded",
    timestamp: new Date().toISOString(),
    services: {
      postgres: postgresCheck,
      pgvector: pgvectorCheck,
      mlEngine: mlEngineCheck,
    },
  };

  return NextResponse.json(body, { status: allHealthy ? 200 : 503 });
}
