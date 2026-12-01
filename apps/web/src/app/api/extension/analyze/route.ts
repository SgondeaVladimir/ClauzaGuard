import { NextRequest, NextResponse } from "next/server";
import type { ContractType, Prisma } from "@clauzaguard/database";
import { CONTRACT_TYPES } from "@clauzaguard/shared";
import {
  authenticateExtensionRequest,
  buildExtensionCorsHeaders,
  extensionOptionsResponse,
} from "@/lib/extension-auth";
import { analyzeTextWithMl } from "@/lib/ml-client";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

function parseContractType(value: string | undefined): ContractType {
  if (
    value &&
    (CONTRACT_TYPES as readonly string[]).includes(value.toUpperCase())
  ) {
    return value.toUpperCase() as ContractType;
  }
  return "TERMS_OF_SERVICE";
}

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
          "Please sign in to ClauzaGuard first to scan webpages with the extension.",
      },
      { status: 401, headers: corsHeaders },
    );
  }

  let createdDocId: string | null = null;

  try {
    const body = (await request.json()) as {
      url?: string;
      title?: string;
      rawText?: string;
      raw_text?: string;
      contractType?: string;
      contract_type?: string;
      languageHint?: string;
      language_hint?: string;
    };

    const rawText = (body.rawText ?? body.raw_text ?? "").trim();
    if (rawText.length < 30) {
      return NextResponse.json(
        {
          error:
            "Not enough legal text found on this webpage (minimum 30 characters).",
        },
        { status: 400, headers: corsHeaders },
      );
    }

    const sourceUrl = (body.url ?? "").trim() || null;
    const contractType = parseContractType(
      body.contractType ?? body.contract_type,
    );
    const languageHint = body.languageHint ?? body.language_hint ?? "auto";

    let defaultTitle = "Webpage Terms Audit";
    if (sourceUrl) {
      try {
        const parsed = new URL(sourceUrl);
        defaultTitle = `${parsed.hostname}${parsed.pathname === "/" ? "" : parsed.pathname}`.slice(
          0,
          90,
        );
      } catch {
        // Keep fallback title
      }
    }
    const title = (body.title ?? "").trim() || defaultTitle;

    // Cap raw webpage text at 45,000 chars for fast < 3s extension latency
    const boundedText = rawText.slice(0, 45_000);

    const doc = await prisma.document.create({
      data: {
        userId: user.id,
        title,
        source: "EXTENSION_WEB",
        sourceUrl,
        contractType,
        language: languageHint === "en" ? "en" : "ro",
        status: "CLASSIFYING",
      },
    });
    createdDocId = doc.id;

    const mlResult = await analyzeTextWithMl({
      rawText: boundedText,
      url: sourceUrl ?? undefined,
      contractType,
      languageHint,
      enablePiiRedaction: true,
    });

    await prisma.$transaction(async (tx) => {
      if (mlResult.findings.length > 0) {
        await tx.clauseFinding.createMany({
          data: mlResult.findings.map((f) => ({
            documentId: doc.id,
            clauseIndex: f.clause_index,
            sectionHeading: f.section_heading ?? null,
            originalText: f.original_text,
            pageNumber: f.page_number ?? 1,
            severity: f.severity,
            classifierConfidence: f.classifier_confidence,
            trapCategories: f.trap_categories,
            plainExplanation: f.plain_explanation ?? null,
            consumerImpact: f.consumer_impact ?? null,
            suggestedRewrite: f.suggested_rewrite ?? null,
            citedLawsJson:
              f.cited_laws.length > 0
                ? (f.cited_laws.map((law) => ({
                    statuteCode: law.statute_code,
                    articleNumber: law.article_number,
                    snippet: law.snippet,
                    relevanceScore: law.relevance_score ?? undefined,
                  })) as Prisma.InputJsonValue)
                : undefined,
          })),
        });
      }

      await tx.document.update({
        where: { id: doc.id },
        data: {
          language: mlResult.detected_language,
          status: "COMPLETED",
          riskScore: mlResult.risk_score,
          executiveSummary: mlResult.executive_summary,
          totalClauses: mlResult.metrics.total_clauses,
          abusiveCount: mlResult.metrics.abusive_count,
          cautionCount: mlResult.metrics.caution_count,
          piiRedactedCount: mlResult.pii_redacted_count,
          omissionAuditJson: mlResult.omission_audit
            ? (mlResult.omission_audit as unknown as Prisma.InputJsonValue)
            : undefined,
          deadlineRadarJson: mlResult.deadline_radar
            ? (mlResult.deadline_radar as unknown as Prisma.InputJsonValue)
            : undefined,
        },
      });
    });

    return NextResponse.json(
      {
        documentId: doc.id,
        title,
        sourceUrl,
        ...mlResult,
      },
      { status: 200, headers: corsHeaders },
    );
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to analyze webpage.";
    if (createdDocId) {
      await prisma.document
        .update({
          where: { id: createdDocId },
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
