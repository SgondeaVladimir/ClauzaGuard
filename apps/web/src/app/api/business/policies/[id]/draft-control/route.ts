import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/lib/auth";
import { draftMissingControlWithMl } from "@/lib/business-ml-client";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export async function POST(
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
    include: { workspace: { select: { industry: true } } },
  });

  if (!policy) {
    return NextResponse.json({ error: "Policy not found" }, { status: 404 });
  }

  try {
    const body = (await request.json()) as {
      controlCode?: string;
      language?: "ro" | "en";
      numberingStyle?: string;
    };
    const controlCode = (body.controlCode ?? "").trim();
    if (!controlCode) {
      return NextResponse.json(
        { error: "Missing required 'controlCode'." },
        { status: 400 },
      );
    }

    const language: "ro" | "en" =
      body.language === "en" || body.language === "ro"
        ? body.language
        : policy.language === "en"
          ? "en"
          : "ro";

    const draft = await draftMissingControlWithMl({
      controlCode,
      language,
      industry: policy.workspace.industry,
      existingNumberingStyle: body.numberingStyle ?? null,
      documentTitle: policy.title,
    });

    // Save freshly generated draftedClause onto the matching ControlAssessment if present
    const ctrl = await prisma.complianceControl.findUnique({
      where: { controlCode },
      select: { id: true },
    });
    if (ctrl) {
      await prisma.controlAssessment
        .update({
          where: { policyId_controlId: { policyId: policy.id, controlId: ctrl.id } },
          data: { draftedClause: draft.drafted_clause },
        })
        .catch(() => {});
    }

    return NextResponse.json(draft);
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to draft missing control.";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
