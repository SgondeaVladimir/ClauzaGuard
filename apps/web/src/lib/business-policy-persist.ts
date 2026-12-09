import type {
  ComplianceFramework,
  ControlCoverageStatus,
  FindingSeverity,
  PolicyCategory,
  PolicyFindingType,
  Prisma,
} from "@clauzaguard/database";
import { COMPLIANCE_FRAMEWORKS, POLICY_CATEGORIES } from "@clauzaguard/shared";
import type { BusinessMlAnalyzeResponse } from "@/lib/business-ml-client";
import { prisma } from "@/lib/prisma";

export function parsePolicyCategory(raw: string | null | undefined): PolicyCategory {
  if (raw && (POLICY_CATEGORIES as readonly string[]).includes(raw.toUpperCase())) {
    return raw.toUpperCase() as PolicyCategory;
  }
  return "GENERAL_GOVERNANCE";
}

export function parseComplianceFrameworks(raw: unknown): ComplianceFramework[] {
  let arr: unknown[] = [];
  if (Array.isArray(raw)) {
    arr = raw;
  } else if (typeof raw === "string") {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) arr = parsed;
    } catch {
      arr = raw.split(",").map((s) => s.trim());
    }
  }
  const valid = arr
    .filter((v): v is string => typeof v === "string")
    .map((v) => v.toUpperCase().trim())
    .filter((v): v is ComplianceFramework =>
      (COMPLIANCE_FRAMEWORKS as readonly string[]).includes(v),
    );
  return valid.length > 0 ? Array.from(new Set(valid)) : ["NIS2_RO", "ISO_27001_2022"];
}

/**
 * Persist Stage B1-B6 findings, control assessments, and readiness scores
 * onto an existing PolicyDocument inside a single Prisma transaction.
 * (PolicyStatement vectors & PolicyContradiction rows are persisted directly by FastAPI.)
 */
export async function persistBusinessAuditResult(
  policyId: string,
  mlResult: BusinessMlAnalyzeResponse,
) {
  const controlCodes = Array.from(
    new Set(mlResult.control_assessments.map((a) => a.control_code)),
  );
  const existingControls =
    controlCodes.length > 0
      ? await prisma.complianceControl.findMany({
          where: { controlCode: { in: controlCodes } },
          select: { id: true, controlCode: true },
        })
      : [];
  const controlIdByCode = new Map(
    existingControls.map((c) => [c.controlCode, c.id]),
  );

  return prisma.$transaction(async (tx) => {
    await tx.policyFinding.deleteMany({ where: { policyId } });
    await tx.controlAssessment.deleteMany({ where: { policyId } });

    if (mlResult.findings.length > 0) {
      await tx.policyFinding.createMany({
        data: mlResult.findings.map((f) => ({
          policyId,
          statementIndex: f.statement_index ?? null,
          sectionHeading: f.section_heading ?? null,
          originalText: f.original_text ?? null,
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
          findingType: f.finding_type as PolicyFindingType,
          severity: f.severity as FindingSeverity,
          confidence: f.confidence,
          issueTitle: f.issue_title,
          explanation: f.explanation,
          auditImpact: f.audit_impact,
          suggestedRewrite: f.suggested_rewrite ?? null,
          suggestedOwner: f.suggested_owner ?? null,
          remediationEffort: f.remediation_effort ?? null,
          citedControlCode: f.cited_control_code ?? null,
        })),
      });
    }

    const assessmentRows = mlResult.control_assessments
      .map((a) => {
        const controlId = controlIdByCode.get(a.control_code);
        if (!controlId) return null;
        return {
          policyId,
          controlId,
          status: a.status as ControlCoverageStatus,
          matchedSection: a.matched_section ?? null,
          matchedStatementIndex: a.matched_statement_index ?? null,
          evidenceSnippet: a.evidence_snippet ?? null,
          gapExplanation: a.gap_explanation ?? null,
          draftedClause: a.drafted_clause ?? null,
        };
      })
      .filter((row): row is NonNullable<typeof row> => row !== null);

    if (assessmentRows.length > 0) {
      await tx.controlAssessment.createMany({ data: assessmentRows });
    }

    return tx.policyDocument.update({
      where: { id: policyId },
      data: {
        language: mlResult.detected_language,
        status: "COMPLETED",
        readinessScore: mlResult.readiness_score,
        complianceSubScore: mlResult.sub_scores.compliance,
        claritySubScore: mlResult.sub_scores.clarity,
        consistencySubScore: mlResult.sub_scores.consistency,
        governanceSubScore: mlResult.sub_scores.governance,
        executiveSummary: mlResult.executive_summary,
        metadataJson:
          mlResult.governance_metadata as unknown as Prisma.InputJsonValue,
        sopFlowAuditJson: mlResult.sop_flow_audit
          ? (mlResult.sop_flow_audit as unknown as Prisma.InputJsonValue)
          : undefined,
        secretsRedactedCount: mlResult.secrets_redacted_count,
        errorMessage: null,
      },
    });
  });
}
