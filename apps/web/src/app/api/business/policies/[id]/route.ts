import { headers } from "next/headers";
import { NextResponse } from "next/server";
import { auth } from "@/lib/auth";
import { prisma } from "@/lib/prisma";
import { shredUploadedFile } from "@/lib/storage";

export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  context: { params: Promise<{ id: string }> },
) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id } = await context.params;
  const policy = await prisma.policyDocument.findFirst({
    where: {
      id,
      workspace: { ownerId: session.user.id },
    },
    include: {
      workspace: {
        select: { id: true, name: true, industry: true, defaultFrameworks: true },
      },
      parentPolicy: {
        select: { id: true, title: true, versionNumber: true, readinessScore: true },
      },
      childVersions: {
        orderBy: { versionNumber: "desc" },
        select: { id: true, title: true, versionNumber: true, readinessScore: true, createdAt: true },
      },
      findings: {
        orderBy: [{ severity: "asc" }, { statementIndex: "asc" }],
      },
      controlAssessments: {
        include: {
          control: {
            select: {
              id: true,
              framework: true,
              controlCode: true,
              title: true,
              category: true,
              statutoryReference: true,
              mandatoryCriteria: true,
            },
          },
        },
        orderBy: { control: { controlCode: "asc" } },
      },
      contradictionsAsSource: {
        include: {
          sourcePolicy: { select: { id: true, title: true } },
          targetPolicy: { select: { id: true, title: true } },
        },
        orderBy: { nliScore: "desc" },
      },
      contradictionsAsTarget: {
        where: { isCrossDocument: true },
        include: {
          sourcePolicy: { select: { id: true, title: true } },
          targetPolicy: { select: { id: true, title: true } },
        },
        orderBy: { nliScore: "desc" },
      },
    },
  });

  if (!policy) {
    return NextResponse.json({ error: "Policy not found" }, { status: 404 });
  }

  return NextResponse.json({ policy });
}

export async function DELETE(
  _request: Request,
  context: { params: Promise<{ id: string }> },
) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id } = await context.params;
  const existing = await prisma.policyDocument.findFirst({
    where: { id, workspace: { ownerId: session.user.id } },
    select: { id: true, fileStorageKey: true },
  });

  if (!existing) {
    return NextResponse.json({ error: "Policy not found" }, { status: 404 });
  }

  await shredUploadedFile(existing.fileStorageKey);
  await prisma.policyDocument.delete({ where: { id: existing.id } });

  return NextResponse.json({ deleted: true, id: existing.id });
}
