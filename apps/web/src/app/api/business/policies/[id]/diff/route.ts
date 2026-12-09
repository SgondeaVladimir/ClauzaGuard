import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/lib/auth";
import { diffPolicyVersionsWithMl } from "@/lib/business-ml-client";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id } = await context.params;
  const policy = await prisma.policyDocument.findFirst({
    where: { id, workspace: { ownerId: session.user.id } },
    select: { id: true, parentPolicyId: true, workspaceId: true },
  });

  if (!policy) {
    return NextResponse.json({ error: "Policy not found" }, { status: 404 });
  }

  const compareTo =
    request.nextUrl.searchParams.get("compareTo") || policy.parentPolicyId;
  if (!compareTo) {
    return NextResponse.json(
      { error: "No previous version available to diff against." },
      { status: 400 },
    );
  }

  // Enforce strict workspace isolation on the comparison target too
  const oldPolicy = await prisma.policyDocument.findFirst({
    where: { id: compareTo, workspace: { ownerId: session.user.id } },
    select: { id: true },
  });
  if (!oldPolicy) {
    return NextResponse.json(
      { error: "Comparison policy version not found" },
      { status: 404 },
    );
  }

  try {
    const diff = await diffPolicyVersionsWithMl({
      oldPolicyId: oldPolicy.id,
      newPolicyId: policy.id,
    });
    return NextResponse.json({ diff });
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to diff policy versions.";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
