import path from "node:path";
import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import type { ContractSource, ContractType, Prisma } from "@clauzaguard/database";
import { CONTRACT_TYPES } from "@clauzaguard/shared";
import { auth } from "@/lib/auth";
import { analyzeFileWithMl, analyzeTextWithMl } from "@/lib/ml-client";
import { prisma } from "@/lib/prisma";
import { triggerLazyRetentionSweep } from "@/lib/retention";
import { saveUploadedFile } from "@/lib/storage";

export const dynamic = "force-dynamic";

const MAX_FILE_BYTES = 15 * 1024 * 1024; // 15 MB per spec
const ALLOWED_EXTS = new Set([".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"]);

function parseContractType(value: string | null | undefined): ContractType {
  if (
    value &&
    (CONTRACT_TYPES as readonly string[]).includes(value.toUpperCase())
  ) {
    return value.toUpperCase() as ContractType;
  }
  return "OTHER";
}

function detectSource(filename: string): ContractSource {
  const ext = path.extname(filename).toLowerCase();
  if (ext === ".png" || ext === ".jpg" || ext === ".jpeg" || ext === ".webp") {
    return "IMAGE_UPLOAD";
  }
  return "PDF_UPLOAD";
}

export async function GET() {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const documents = await prisma.document.findMany({
    where: { userId: session.user.id },
    orderBy: { createdAt: "desc" },
    select: {
      id: true,
      title: true,
      source: true,
      contractType: true,
      language: true,
      status: true,
      riskScore: true,
      executiveSummary: true,
      totalClauses: true,
      abusiveCount: true,
      cautionCount: true,
      piiRedactedCount: true,
      createdAt: true,
    },
  });

  const totalTraps = documents.reduce(
    (sum, doc) => sum + doc.abusiveCount + doc.cautionCount,
    0,
  );
  const totalPiiRedacted = documents.reduce(
    (sum, doc) => sum + doc.piiRedactedCount,
    0,
  );
  const scored = documents.filter((d) => typeof d.riskScore === "number");
  const avgRiskScore =
    scored.length > 0
      ? Math.round(
          scored.reduce((sum, d) => sum + (d.riskScore ?? 0), 0) /
            scored.length,
        )
      : 0;

  return NextResponse.json({
    documents,
    stats: {
      totalDocuments: documents.length,
      totalTraps,
      totalPiiRedacted,
      avgRiskScore,
    },
  });
}

export async function POST(request: NextRequest) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json(
      { error: "Please sign in to audit contracts." },
      { status: 401 },
    );
  }

  // Opportunistically enforce 30-day uploaded file retention policy in background
  triggerLazyRetentionSweep();

  const contentType = request.headers.get("content-type") ?? "";
  let createdDocId: string | null = null;

  try {
    if (contentType.includes("multipart/form-data")) {
      const formData = await request.formData();
      const uploaded = formData.get("file");
      if (!(uploaded instanceof File)) {
        return NextResponse.json(
          { error: "Missing contract file upload." },
          { status: 400 },
        );
      }

      if (uploaded.size === 0) {
        return NextResponse.json(
          { error: "Uploaded file is empty." },
          { status: 400 },
        );
      }
      if (uploaded.size > MAX_FILE_BYTES) {
        return NextResponse.json(
          { error: "File exceeds the 15 MB maximum upload limit." },
          { status: 413 },
        );
      }

      const ext = path.extname(uploaded.name).toLowerCase();
      if (!ALLOWED_EXTS.has(ext)) {
        return NextResponse.json(
          {
            error: `Unsupported file type '${ext}'. Accepted: .pdf, .docx, .png, .jpg`,
          },
          { status: 400 },
        );
      }

      const contractType = parseContractType(
        String(formData.get("contractType") ?? "OTHER"),
      );
      const languageHint = String(formData.get("languageHint") ?? "auto");
      const titleInput = String(formData.get("title") ?? "").trim();
      const title = titleInput || uploaded.name;

      const doc = await prisma.document.create({
        data: {
          userId: session.user.id,
          title,
          source: detectSource(uploaded.name),
          contractType,
          language: languageHint === "en" ? "en" : "ro",
          status: "PARSING_OCR",
        },
      });
      createdDocId = doc.id;

      const buffer = Buffer.from(await uploaded.arrayBuffer());
      const storageKey = await saveUploadedFile(
        session.user.id,
        doc.id,
        uploaded.name,
        buffer,
      );

      await prisma.document.update({
        where: { id: doc.id },
        data: { fileStorageKey: storageKey, status: "CLASSIFYING" },
      });

      const mlResult = await analyzeFileWithMl({
        buffer,
        filename: uploaded.name,
        mimeType: uploaded.type || "application/pdf",
        contractType,
        languageHint,
        enablePiiRedaction: true,
      });

      const updated = await prisma.$transaction(async (tx) => {
        if (mlResult.findings.length > 0) {
          await tx.clauseFinding.createMany({
            data: mlResult.findings.map((f) => ({
              documentId: doc.id,
              clauseIndex: f.clause_index,
              sectionHeading: f.section_heading ?? null,
              originalText: f.original_text,
              pageNumber: f.page_number ?? null,
              boundingBoxJson: f.bounding_box
                ? ({
                    x0: f.bounding_box.x0,
                    y0: f.bounding_box.y0,
                    x1: f.bounding_box.x1,
                    y1: f.bounding_box.y1,
                    pageWidth: f.bounding_box.page_width ?? undefined,
                    pageHeight: f.bounding_box.page_height ?? undefined,
                  } as Prisma.InputJsonValue)
                : undefined,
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

        return tx.document.update({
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
            errorMessage:
              mlResult.low_quality_pages && mlResult.low_quality_pages.length > 0
                ? `Low OCR readability detected on page(s): ${mlResult.low_quality_pages.join(", ")}`
                : null,
          },
        });
      });

      return NextResponse.json(
        {
          id: updated.id,
          document: updated,
          metrics: mlResult.metrics,
        },
        { status: 201 },
      );
    }

    // JSON pasted-text flow
    const body = (await request.json()) as {
      title?: string;
      rawText?: string;
      contractType?: string;
      languageHint?: string;
      url?: string;
    };

    const rawText = (body.rawText ?? "").trim();
    if (rawText.length < 20) {
      return NextResponse.json(
        { error: "Please paste at least 20 characters of contract text." },
        { status: 400 },
      );
    }

    const contractType = parseContractType(body.contractType);
    const languageHint = body.languageHint ?? "auto";
    const title = (body.title ?? "").trim() || "Pasted Contract Audit";

    const doc = await prisma.document.create({
      data: {
        userId: session.user.id,
        title,
        source: "PASTE_TEXT",
        sourceUrl: body.url ?? null,
        contractType,
        language: languageHint === "en" ? "en" : "ro",
        status: "CLASSIFYING",
      },
    });
    createdDocId = doc.id;

    const mlResult = await analyzeTextWithMl({
      rawText,
      contractType,
      languageHint,
      url: body.url,
      enablePiiRedaction: true,
    });

    const updated = await prisma.$transaction(async (tx) => {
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

      return tx.document.update({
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
        id: updated.id,
        document: updated,
        metrics: mlResult.metrics,
      },
      { status: 201 },
    );
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to analyze contract.";
    if (createdDocId) {
      await prisma.document
        .update({
          where: { id: createdDocId },
          data: { status: "FAILED", errorMessage: message.slice(0, 500) },
        })
        .catch(() => {});
    }
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
