import { headers } from "next/headers";
import { notFound, redirect } from "next/navigation";
import type { DeadlineRadar, OmissionAudit } from "@clauzaguard/shared";
import {
  AuditWorkspace,
  type AuditDocumentPayload,
} from "@/components/audit/AuditWorkspace";
import type { LawCitationItem } from "@/components/audit/CitationModal";
import type { AuditClauseItem } from "@/components/audit/ClauseCard";
import { auth } from "@/lib/auth";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export default async function ScanAuditPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const session = await auth.api.getSession({ headers: await headers() });
  const { id } = await params;

  if (!session) {
    redirect(`/auth/login?next=/scan/${id}`);
  }

  const document = await prisma.document.findFirst({
    where: { id, userId: session.user.id },
    include: {
      clauses: { orderBy: { clauseIndex: "asc" } },
      actionDrafts: { orderBy: { createdAt: "desc" } },
    },
  });

  if (!document) {
    notFound();
  }

  const payload: AuditDocumentPayload = {
    id: document.id,
    title: document.title,
    source: document.source,
    contractType: document.contractType,
    language: document.language,
    status: document.status,
    riskScore: document.riskScore,
    executiveSummary: document.executiveSummary,
    totalClauses: document.totalClauses,
    abusiveCount: document.abusiveCount,
    cautionCount: document.cautionCount,
    piiRedactedCount: document.piiRedactedCount,
    omissionAudit:
      (document.omissionAuditJson as unknown as OmissionAudit | null) ?? null,
    deadlineRadar:
      (document.deadlineRadarJson as unknown as DeadlineRadar | null) ?? null,
    hasStoredFile: Boolean(document.fileStorageKey),
    errorMessage: document.errorMessage,
    createdAt: document.createdAt.toISOString(),
    savedDrafts: document.actionDrafts.map((d) => ({
      id: d.id,
      draftType: d.draftType,
      language: d.language,
      subjectLine: d.subjectLine,
      bodyText: d.bodyText,
      createdAt: d.createdAt.toISOString(),
    })),
    clauses: document.clauses.map((c) => ({
      id: c.id,
      clauseIndex: c.clauseIndex,
      sectionHeading: c.sectionHeading,
      originalText: c.originalText,
      pageNumber: c.pageNumber,
      boundingBoxJson:
        (c.boundingBoxJson as AuditClauseItem["boundingBoxJson"]) ?? null,
      severity: c.severity,
      classifierConfidence: c.classifierConfidence,
      trapCategories: c.trapCategories,
      plainExplanation: c.plainExplanation,
      consumerImpact: c.consumerImpact,
      suggestedRewrite: c.suggestedRewrite,
      citedLawsJson: Array.isArray(c.citedLawsJson)
        ? (c.citedLawsJson as unknown as LawCitationItem[])
        : null,
    })),
  };

  return <AuditWorkspace document={payload} />;
}
