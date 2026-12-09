import { NextRequest, NextResponse } from "next/server";
import { toAppMode } from "@clauzaguard/shared";
import {
  authenticateExtensionRequest,
  buildExtensionCorsHeaders,
  extensionOptionsResponse,
} from "@/lib/extension-auth";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export function OPTIONS(request: NextRequest) {
  return extensionOptionsResponse(request);
}

export async function GET(request: NextRequest) {
  const corsHeaders = buildExtensionCorsHeaders(request);
  const user = await authenticateExtensionRequest(request);

  if (!user) {
    return NextResponse.json(
      { authenticated: false, user: null, preferredMode: "CONSUMER", mode: "consumer" },
      { status: 200, headers: corsHeaders },
    );
  }

  const dbUser = await prisma.user.findUnique({
    where: { id: user.id },
    select: { preferredMode: true },
  });
  const preferredMode = dbUser?.preferredMode ?? "CONSUMER";

  return NextResponse.json(
    {
      authenticated: true,
      user,
      preferredMode,
      mode: toAppMode(preferredMode),
    },
    { status: 200, headers: corsHeaders },
  );
}
