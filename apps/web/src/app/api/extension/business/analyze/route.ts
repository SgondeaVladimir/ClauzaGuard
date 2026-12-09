import { NextRequest, NextResponse } from "next/server";
import { analyzePolicyTextWithMl } from "@/lib/business-ml-client";
import {
  parseComplianceFrameworks,
  parsePolicyCategory,
  persistBusinessAuditResult,
} from "@/lib/business-policy-persist";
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

export async function POST(request: NextRequest) {
  const corsHeaders = buildExtensionCorsHeaders(request);
  const user = await authenticateExtensionRequest(request);

  if (!user) {
    return NextResponse.json(
      {
        error:
          "Please sign in to ClauzaGuard first to audit internal wiki policies with the extension.",
      },
      { status: 401, headers: corsHeaders },
    );
  }

  let createdPolicyId: string | null = null;

  try {
    const body = (await request.json()) as {
      url?: string;
      title?: string;
      rawText?: string;
      raw_text?: string;
      workspaceId?: string;
      category?: string;
      targetFrameworks?: string[] | string;
      target_frameworks?: string[] | string;
      languageHint?: string;
      language_hint?: string;
      checkCrossDocContradictions?: boolean;
    };

    const rawText = (body.rawText ?? body.raw_text ?? "").trim();
    if (rawText.length < 30) {
      return NextResponse.json(
        {
          error:
            "Not enough policy or SOP text found on this webpage (minimum 30 characters).",
        },
        { status: 400, headers: corsHeaders },
      );
    }

    // Strict multi-tenant workspace resolution (enforces ownerId === user.id)
    let workspace = body.workspaceId
      ? await prisma.corporateWorkspace.findFirst({
          where: { id: body.workspaceId, ownerId: user.id },
        })
      : await prisma.corporateWorkspace.findFirst({
          where: { ownerId: user.id },
          orderBy: { createdAt: "asc" },
        });

    if (!workspace && body.workspaceId) {
      return NextResponse.json(
        { error: "Corporate workspace not found" },
        { status: 404, headers: corsHeaders },
      );
    }

    if (!workspace) {
      workspace = await prisma.corporateWorkspace.create({
        data: {
          ownerId: user.id,
          name: user.name
            ? `${user.name}'s Organization`
            : "My Corporate Workspace",
          defaultFrameworks: ["NIS2_RO", "ISO_27001_2022", "SOP_QUALITY"],
        },
      });
    }

    const sourceUrl = (body.url ?? "").trim() || null;
    const category = parsePolicyCategory(body.category ?? "PROCEDURE_SOP");
    const rawFrameworks = body.targetFrameworks ?? body.target_frameworks;
    const targetFrameworks =
      rawFrameworks &&
      (Array.isArray(rawFrameworks)
        ? rawFrameworks.length > 0
        : rawFrameworks.trim().length > 0)
        ? parseComplianceFrameworks(rawFrameworks)
        : (["SOP_QUALITY"] as const).slice();

    const languageHintRaw = (
      body.languageHint ??
      body.language_hint ??
      "auto"
    ).toLowerCase();
    const languageHint =
      languageHintRaw === "ro" || languageHintRaw === "en"
        ? languageHintRaw
        : "auto";

    let defaultTitle = "Internal Wiki Policy Audit";
    if (sourceUrl) {
      try {
        const parsed = new URL(sourceUrl);
        defaultTitle =
          `${parsed.hostname}${parsed.pathname === "/" ? "" : parsed.pathname}`.slice(
            0,
            100,
          );
      } catch {
        // Keep fallback title
      }
    }
    const title = (body.title ?? "").trim().slice(0, 140) || defaultTitle;
    const boundedText = rawText.slice(0, 48_000);

    const policy = await prisma.policyDocument.create({
      data: {
        workspaceId: workspace.id,
        title,
        category,
        language: languageHint === "en" ? "en" : "ro",
        targetFrameworks: [...targetFrameworks],
        status: "CLASSIFYING",
      },
    });
    createdPolicyId = policy.id;

    const mlResult = await analyzePolicyTextWithMl({
      rawText: boundedText,
      workspaceId: workspace.id,
      policyId: policy.id,
      category,
      targetFrameworks: [...targetFrameworks],
      languageHint,
      checkCrossDocContradictions: body.checkCrossDocContradictions !== false,
    });

    await persistBusinessAuditResult(policy.id, mlResult);

    return NextResponse.json(
      {
        policyId: policy.id,
        workspaceId: workspace.id,
        workspaceName: workspace.name,
        title,
        category,
        targetFrameworks: [...targetFrameworks],
        sourceUrl,
        ...mlResult,
      },
      { status: 200, headers: corsHeaders },
    );
  } catch (err) {
    const message =
      err instanceof Error
        ? err.message
        : "Failed to audit corporate wiki page.";
    if (createdPolicyId) {
      await prisma.policyDocument
        .update({
          where: { id: createdPolicyId },
          data: { status: "FAILED", errorMessage: message.slice(0, 500) },
        })
        .catch(() => {});
    }
    return NextResponse.json(
      { error: message },
      { status: 500, headers: corsHeaders },
    );
  }
}
