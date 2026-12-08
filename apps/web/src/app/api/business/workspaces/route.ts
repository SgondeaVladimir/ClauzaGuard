import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { CreateWorkspaceRequestSchema } from "@clauzaguard/shared";
import { auth } from "@/lib/auth";
import { getOrCreateDefaultWorkspace } from "@/lib/business-workspace";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export async function GET() {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { workspaces, activeWorkspace } = await getOrCreateDefaultWorkspace(
    session.user.id,
  );

  return NextResponse.json({
    workspaces,
    activeWorkspaceId: activeWorkspace.id,
  });
}

export async function POST(request: NextRequest) {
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

  const parsed = CreateWorkspaceRequestSchema.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json(
      {
        error: "Invalid workspace payload",
        details: parsed.error.flatten(),
      },
      { status: 400 },
    );
  }

  const workspace = await prisma.corporateWorkspace.create({
    data: {
      ownerId: session.user.id,
      name: parsed.data.name,
      industry: parsed.data.industry || null,
      defaultFrameworks: parsed.data.defaultFrameworks,
    },
    include: {
      _count: {
        select: {
          policies: true,
          contradictions: { where: { resolved: false } },
        },
      },
    },
  });

  return NextResponse.json({ workspace }, { status: 201 });
}
