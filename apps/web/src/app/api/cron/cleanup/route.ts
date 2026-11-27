import { NextRequest, NextResponse } from "next/server";
import { purgeExpiredContractFiles } from "@/lib/retention";

export const dynamic = "force-dynamic";

const SERVICE_TOKEN =
  process.env.ML_SERVICE_TOKEN ?? "clauzaguard-dev-service-token";

export async function POST(request: NextRequest) {
  const providedToken = request.headers.get("x-service-token");
  if (providedToken !== SERVICE_TOKEN) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const result = await purgeExpiredContractFiles(30);
  return NextResponse.json({
    ok: true,
    retentionDays: 30,
    ...result,
    timestamp: new Date().toISOString(),
  });
}
