import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/lib/auth";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export async function PATCH(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id } = await context.params;
  const existing = await prisma.policyContradiction.findFirst({
    where: { id, workspace: { ownerId: session.user.id } },
    select: { id: true, resolved: true },
  });

  if (!existing) {
    return NextResponse.json(
      { error: "Contradiction not found" },
      { status: 404 },
    );
  }

  let resolved = !existing.resolved;
  try {
    const body = (await request.json()) as { resolved?: boolean };
    if (typeof body.resolved === "boolean") {
      resolved = body.resolved;
    }
  } catch {
    // Allow empty toggle PATCH
  }

  const updated = await prisma.policyContradiction.update({
    where: { id: existing.id },
    data: { resolved },
  });

  return NextResponse.json({ contradiction: updated });
}
