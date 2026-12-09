import { headers } from "next/headers";
import { notFound, redirect } from "next/navigation";
import {
  PolicyAuditWorkspace,
  type PolicyAuditPayload,
} from "@/components/business/PolicyAuditWorkspace";
import type { ContradictionViewItem } from "@/components/business/ContradictionCompareCard";
import type { PolicyFindingItem } from "@/components/business/RedlineDiffCard";
import { auth } from "@/lib/auth";
import type {
  BusinessGovernanceMetadata,
  BusinessSopFlowAudit,
} from "@/lib/business-ml-client";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export default async function BusinessPolicyDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const session = await auth.api.getSession({ headers: await headers() });
  const { id } = await params;

  if (!session) {
    redirect(`/auth/login?next=/business/policies/${id}`);
  }

  const policy = await prisma.policyDocument.findFirst({
    where: {
      id,
      workspace: { ownerId: session.user.id },
    },
    include: {
      parentPolicy: {
        select: {
          id: true,
          title: true,
          versionNumber: true,
          readinessScore: true,
        },
      },
      childVersions: {
        orderBy: { versionNumber: "desc" },
        select: {
          id: true,
          title: true,
          versionNumber: true,
          readinessScore: true,
        },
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
    notFound();
  }

  // Merge and deduplicate contradictions involving this policy
  const seenContradictionIds = new Set<string>();
  const mergedContradictions: ContradictionViewItem[] = [];
  for (const row of [
    ...policy.contradictionsAsSource,
    ...policy.contradictionsAsTarget,
  ]) {
    if (seenContradictionIds.has(row.id)) continue;
    seenContradictionIds.add(row.id);
    mergedContradictions.push({
      id: row.id,
      isCrossDocument: row.isCrossDocument,
      sourcePolicyId: row.sourcePolicyId,
      sourcePolicyTitle: row.sourcePolicy.title,
      targetPolicyId: row.targetPolicyId,
      targetPolicyTitle: row.targetPolicy.title,
      sourceSection: row.sourceSection,
      sourceExcerpt: row.sourceExcerpt,
      targetSection: row.targetSection,
      targetExcerpt: row.targetExcerpt,
      nliScore: row.nliScore,
      severity: row.severity,
      conflictSummary: row.conflictSummary,
      recommendedFix: row.recommendedFix,
      resolved: row.resolved,
    });
  }

  const payload: PolicyAuditPayload = {
    id: policy.id,
    title: policy.title,
    category: policy.category,
    versionNumber: policy.versionNumber,
    language: policy.language,
    targetFrameworks: policy.targetFrameworks,
    status: policy.status,
    readinessScore: policy.readinessScore ?? 0,
    complianceSubScore: policy.complianceSubScore ?? 0,
    claritySubScore: policy.claritySubScore ?? 0,
    consistencySubScore: policy.consistencySubScore ?? 100,
    governanceSubScore: policy.governanceSubScore ?? 0,
    executiveSummary: policy.executiveSummary,
    secretsRedactedCount: policy.secretsRedactedCount,
    fileStorageKey: policy.fileStorageKey,
    metadata:
      (policy.metadataJson as unknown as BusinessGovernanceMetadata | null) ??
      null,
    sopFlowAudit:
      (policy.sopFlowAuditJson as unknown as BusinessSopFlowAudit | null) ??
      null,
    parentPolicy: policy.parentPolicy,
    childVersions: policy.childVersions,
    findings: policy.findings.map((f) => ({
      id: f.id,
      statementIndex: f.statementIndex,
      sectionHeading: f.sectionHeading,
      originalText: f.originalText,
      pageNumber: f.pageNumber,
      boundingBoxJson:
        (f.boundingBoxJson as PolicyFindingItem["boundingBoxJson"]) ?? null,
      findingType: f.findingType,
      severity: f.severity,
      confidence: f.confidence,
      issueTitle: f.issueTitle,
      explanation: f.explanation,
      auditImpact: f.auditImpact,
      suggestedRewrite: f.suggestedRewrite,
      suggestedOwner: f.suggestedOwner,
      remediationEffort: f.remediationEffort,
      citedControlCode: f.citedControlCode,
    })),
    controlAssessments: policy.controlAssessments.map((a) => ({
      id: a.id,
      status: a.status,
      matchedSection: a.matchedSection,
      matchedStatementIndex: a.matchedStatementIndex,
      evidenceSnippet: a.evidenceSnippet,
      gapExplanation: a.gapExplanation,
      draftedClause: a.draftedClause,
      control: a.control,
    })),
    contradictions: mergedContradictions,
  };

  return <PolicyAuditWorkspace policy={payload} />;
}
