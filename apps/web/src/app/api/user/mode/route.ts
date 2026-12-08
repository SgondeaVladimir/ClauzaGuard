import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import {
  toAppMode,
  toWorkspaceMode,
  UpdateUserModeRequestSchema,
} from "@clauzaguard/shared";
import { auth } from "@/lib/auth";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export async function GET() {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const user = await prisma.user.findUnique({
    where: { id: session.user.id },
    select: { preferredMode: true },
  });

  const preferredMode = user?.preferredMode ?? "CONSUMER";
  return NextResponse.json({
    preferredMode,
    mode: toAppMode(preferredMode),
  });
}

export async function PATCH(request: NextRequest) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON payload" }, { status: 400 });
  }

  const parsed = UpdateUserModeRequestSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json(
      { error: "Invalid workspace mode", details: parsed.error.flatten() },
      { status: 400 },
    );
  }

  const raw = parsed.data.preferredMode ?? parsed.data.mode;
  if (!raw) {
    return NextResponse.json(
      { error: "Missing 'mode' or 'preferredMode' field" },
      { status: 400 },
    );
  }

  const preferredMode = toWorkspaceMode(raw);

  await prisma.user.update({
    where: { id: session.user.id },
    data: { preferredMode },
  });

  return NextResponse.json({
    preferredMode,
    mode: toAppMode(preferredMode),
  });
}
