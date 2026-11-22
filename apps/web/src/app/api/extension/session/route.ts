import { NextRequest, NextResponse } from "next/server";
import {
  authenticateExtensionRequest,
  buildExtensionCorsHeaders,
  extensionOptionsResponse,
} from "@/lib/extension-auth";

export const dynamic = "force-dynamic";

export function OPTIONS(request: NextRequest) {
  return extensionOptionsResponse(request);
}

export async function GET(request: NextRequest) {
  const corsHeaders = buildExtensionCorsHeaders(request);
  const user = await authenticateExtensionRequest(request);

  if (!user) {
    return NextResponse.json(
      { authenticated: false, user: null },
      { status: 200, headers: corsHeaders },
    );
  }

  return NextResponse.json(
    { authenticated: true, user },
    { status: 200, headers: corsHeaders },
  );
}
