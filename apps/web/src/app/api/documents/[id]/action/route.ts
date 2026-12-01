import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import type { OmissionAudit } from "@clauzaguard/shared";
import { auth } from "@/lib/auth";
import { generateActionWithMl } from "@/lib/ml-client";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

type StoredCitation = {
  statuteCode?: string;
  articleNumber?: string;
  snippet?: string;
  relevanceScore?: number;
};

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id } = await context.params;
  const body = (await request.json()) as {
    draftType?: "NEGOTIATION_EMAIL" | "ANPC_COMPLAINT" | "WITHDRAWAL_NOTICE";
    language?: "ro" | "en";
    tone?: "polite" | "firm";
  };

  const draftType = body.draftType ?? "NEGOTIATION_EMAIL";
  const language = body.language === "en" ? "en" : "ro";
  const tone = body.tone === "firm" ? "firm" : "polite";

  const document = await prisma.document.findFirst({
    where: { id, userId: session.user.id },
    include: {
      clauses: {
        orderBy: { clauseIndex: "asc" },
      },
    },
  });

  if (!document) {
    return NextResponse.json({ error: "Document not found" }, { status: 404 });
  }

  const flagged = document.clauses.filter(
    (c) => c.severity === "ABUSIVE" || c.severity === "CAUTION",
  );
  const findingsSource = flagged.length > 0 ? flagged : document.clauses.slice(0, 3);

  if (findingsSource.length === 0) {
    return NextResponse.json(
      { error: "No contract clauses available to generate a draft." },
      { status: 400 },
    );
  }

  const omissionAudit = document.omissionAuditJson as unknown as OmissionAudit | null;
  const missingProtections =
    draftType === "NEGOTIATION_EMAIL" &&
    omissionAudit &&
    !omissionAudit.is_short_excerpt &&
    Array.isArray(omissionAudit.missing_protections)
      ? omissionAudit.missing_protections.map((m) => ({
          code: m.code,
          title: m.title,
          importance: m.importance,
          suggested_clause: m.suggested_clause,
          legal_basis: m.legal_basis,
        }))
      : [];

  try {
    const mlDraft = await generateActionWithMl({
      draftType,
      language,
      tone,
      findings: findingsSource.map((c) => {
        const rawLaws = Array.isArray(c.citedLawsJson)
          ? (c.citedLawsJson as StoredCitation[])
          : [];
        return {
          section_heading: c.sectionHeading,
          original_text: c.originalText,
          severity: c.severity,
          plain_explanation: c.plainExplanation,
          suggested_rewrite: c.suggestedRewrite,
          cited_laws: rawLaws
            .filter((l) => l.statuteCode && l.articleNumber)
            .map((l) => ({
              statute_code: l.statuteCode!,
              article_number: l.articleNumber!,
              snippet: l.snippet ?? "",
              relevance_score: l.relevanceScore,
            })),
        };
      }),
      missingProtections,
    });

    const savedDraft = await prisma.actionDraft.create({
      data: {
        documentId: document.id,
        draftType,
        language,
        subjectLine: mlDraft.subject_line,
        bodyText: mlDraft.body_text,
      },
    });

    return NextResponse.json(
      {
        draft: savedDraft,
        providerUsed: mlDraft.provider_used ?? "unknown",
      },
      { status: 201 },
    );
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to generate action draft.";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
