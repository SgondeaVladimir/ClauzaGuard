import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import ExcelJS from "exceljs";
import { BUSINESS_AUDIT_DISCLAIMER } from "@clauzaguard/shared";
import { auth } from "@/lib/auth";
import type { BusinessGovernanceMetadata } from "@/lib/business-ml-client";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

function slugify(title: string): string {
  return (
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 48) || "policy"
  );
}

function escapeCsvCell(value: string | null | undefined): string {
  const s = (value ?? "").replace(/\r?\n/g, " ");
  if (/[",]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id } = await context.params;
  const format = (
    request.nextUrl.searchParams.get("format") ?? "xlsx"
  ).toLowerCase();

  if (!["csv", "xlsx", "md"].includes(format)) {
    return NextResponse.json(
      { error: "Unsupported export format. Use format=csv, xlsx, or md." },
      { status: 400 },
    );
  }

  const policy = await prisma.policyDocument.findFirst({
    where: { id, workspace: { ownerId: session.user.id } },
    include: {
      workspace: { select: { name: true, industry: true } },
      findings: { orderBy: [{ severity: "asc" }, { statementIndex: "asc" }] },
      controlAssessments: {
        include: { control: true },
        orderBy: { control: { controlCode: "asc" } },
      },
      contradictionsAsSource: {
        include: { targetPolicy: { select: { title: true } } },
        orderBy: { nliScore: "desc" },
      },
    },
  });

  if (!policy) {
    return NextResponse.json({ error: "Policy not found" }, { status: 404 });
  }

  const baseName = `clauzaguard-${slugify(policy.title)}-v${policy.versionNumber}`;
  const disclaimer =
    policy.language === "en"
      ? BUSINESS_AUDIT_DISCLAIMER.en
      : BUSINESS_AUDIT_DISCLAIMER.ro;

  // 1. CSV Compliance Mapping Matrix
  if (format === "csv") {
    const header = [
      "Control ID",
      "Framework",
      "Category",
      "Requirement",
      "Statutory Reference",
      "Status",
      "Matched Policy Section",
      "Evidence Snippet",
      "Remediation / Gap Explanation",
      "Drafted Clause",
    ];
    const rows = policy.controlAssessments.map((a) =>
      [
        a.control.controlCode,
        a.control.framework,
        a.control.category,
        a.control.title,
        a.control.statutoryReference,
        a.status,
        a.matchedSection ?? "",
        a.evidenceSnippet ?? "",
        a.gapExplanation ?? "",
        a.draftedClause ?? "",
      ]
        .map(escapeCsvCell)
        .join(","),
    );
    const footer = [
      "",
      [escapeCsvCell("LEGAL DISCLAIMER"), escapeCsvCell(disclaimer)].join(","),
    ];
    // UTF-8 BOM ensures Excel renders Romanian diacritics cleanly
    const csvContent = "\uFEFF" + [header.join(","), ...rows, ...footer].join("\r\n");

    return new NextResponse(csvContent, {
      status: 200,
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": `attachment; filename="${baseName}-compliance-matrix.csv"`,
      },
    });
  }

  // 2. Styled Excel (.xlsx) Compliance Mapping Matrix + Findings Workbook
  if (format === "xlsx") {
    const workbook = new ExcelJS.Workbook();
    workbook.creator = "ClauzaGuard Business";
    workbook.created = new Date();

    const matrixSheet = workbook.addWorksheet("Compliance Matrix", {
      views: [{ state: "frozen", ySplit: 1 }],
    });
    matrixSheet.columns = [
      { header: "Control ID", key: "code", width: 28 },
      { header: "Framework", key: "framework", width: 16 },
      { header: "Category", key: "category", width: 24 },
      { header: "Requirement", key: "title", width: 42 },
      { header: "Statutory Reference", key: "ref", width: 32 },
      { header: "Status", key: "status", width: 15 },
      { header: "Matched Section", key: "section", width: 28 },
      { header: "Evidence Snippet", key: "evidence", width: 45 },
      { header: "Remediation Needed", key: "gap", width: 45 },
    ];

    const headerRow = matrixSheet.getRow(1);
    headerRow.font = { bold: true, color: { argb: "FFFFFFFF" } };
    headerRow.fill = {
      type: "pattern",
      pattern: "solid",
      fgColor: { argb: "FF0F172A" },
    };
    headerRow.alignment = { vertical: "middle", wrapText: true };
    headerRow.height = 24;

    const statusColors: Record<string, { bg: string; fg: string }> = {
      COVERED: { bg: "FFD1FAE5", fg: "FF065F46" },
      PARTIAL: { bg: "FFFEF3C7", fg: "FF92400E" },
      MISSING: { bg: "FFFEE2E2", fg: "FF991B1B" },
      CONFLICTING: { bg: "FFFECACA", fg: "FF7F1D1D" },
    };

    for (const a of policy.controlAssessments) {
      const row = matrixSheet.addRow({
        code: a.control.controlCode,
        framework: a.control.framework,
        category: a.control.category,
        title: a.control.title,
        ref: a.control.statutoryReference,
        status: a.status,
        section: a.matchedSection ?? "—",
        evidence: a.evidenceSnippet ?? "—",
        gap: a.gapExplanation ?? "Compliant",
      });
      row.alignment = { vertical: "top", wrapText: true };
      const colors = statusColors[a.status];
      if (colors) {
        const statusCell = row.getCell("status");
        statusCell.font = { bold: true, color: { argb: colors.fg } };
        statusCell.fill = {
          type: "pattern",
          pattern: "solid",
          fgColor: { argb: colors.bg },
        };
      }
    }

    matrixSheet.addRow({});
    const discRow = matrixSheet.addRow({
      code: "AUDIT DISCLAIMER",
      framework: policy.language.toUpperCase(),
      category: "ClauzaGuard Business",
      title: disclaimer,
    });
    discRow.font = { italic: true, color: { argb: "FF475569" } };

    // Sheet 2: Executive Summary & Findings Redlines
    const findingsSheet = workbook.addWorksheet("Findings & Redlines", {
      views: [{ state: "frozen", ySplit: 1 }],
    });
    findingsSheet.columns = [
      { header: "Severity", key: "severity", width: 12 },
      { header: "Type", key: "type", width: 22 },
      { header: "Section", key: "section", width: 26 },
      { header: "Issue", key: "issue", width: 34 },
      { header: "Original Text", key: "original", width: 42 },
      { header: "Audit-Ready Rewrite", key: "rewrite", width: 48 },
      { header: "Suggested Owner", key: "owner", width: 24 },
      { header: "Effort", key: "effort", width: 14 },
      { header: "Control", key: "control", width: 22 },
    ];
    const fHeader = findingsSheet.getRow(1);
    fHeader.font = { bold: true, color: { argb: "FFFFFFFF" } };
    fHeader.fill = {
      type: "pattern",
      pattern: "solid",
      fgColor: { argb: "FF0284C7" },
    };
    fHeader.height = 24;

    for (const f of policy.findings) {
      const r = findingsSheet.addRow({
        severity: f.severity,
        type: f.findingType,
        section: f.sectionHeading ?? "Header",
        issue: f.issueTitle,
        original: f.originalText ?? "—",
        rewrite: f.suggestedRewrite ?? "—",
        owner: f.suggestedOwner ?? "—",
        effort: f.remediationEffort ?? "—",
        control: f.citedControlCode ?? "—",
      });
      r.alignment = { vertical: "top", wrapText: true };
    }

    const buffer = await workbook.xlsx.writeBuffer();
    return new NextResponse(new Uint8Array(buffer), {
      status: 200,
      headers: {
        "Content-Type":
          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "Content-Disposition": `attachment; filename="${baseName}-compliance-matrix.xlsx"`,
      },
    });
  }

  // 3. Markdown Executive Audit Report (.md) with 30/60/90-day remediation roadmap
  const meta = policy.metadataJson as BusinessGovernanceMetadata | null;
  const quickWins = policy.findings.filter(
    (f) => f.remediationEffort === "QUICK_WIN" || f.severity === "CRITICAL",
  );
  const moderate = policy.findings.filter(
    (f) => f.remediationEffort === "MODERATE" && f.severity !== "CRITICAL",
  );
  const structural = policy.findings.filter(
    (f) => f.remediationEffort === "STRUCTURAL" && f.severity !== "CRITICAL",
  );

  const mdLines: string[] = [
    `# ClauzaGuard Business — Executive Audit Report`,
    ``,
    `- **Policy Title:** ${policy.title} (v${policy.versionNumber})`,
    `- **Workspace:** ${policy.workspace.name}`,
    `- **Category:** ${policy.category}`,
    `- **Target Frameworks:** ${policy.targetFrameworks.join(", ")}`,
    `- **Audit Readiness Score:** **${policy.readinessScore ?? 0} / 100**`,
    `  - Compliance (45%): ${policy.complianceSubScore ?? 0}/100`,
    `  - Clarity & Accountability (25%): ${policy.claritySubScore ?? 0}/100`,
    `  - Consistency (15%): ${policy.consistencySubScore ?? 0}/100`,
    `  - Governance Hygiene (15%): ${policy.governanceSubScore ?? 0}/100`,
    `- **Corporate Secrets & PII Redacted Locally:** ${policy.secretsRedactedCount}`,
    ``,
    `## Executive Summary`,
    ``,
    policy.executiveSummary ?? "Audit completed.",
    ``,
    `## Governance Metadata Hygiene`,
    ``,
    `| Field | Value |`,
    `| --- | --- |`,
    `| Document ID | ${meta?.document_id ?? "Missing"} |`,
    `| Version | ${meta?.version ?? "Missing"} |`,
    `| Owner Role | ${meta?.owner ?? "Missing"} |`,
    `| Approver Role | ${meta?.approver ?? "Missing"} |`,
    `| Effective Date | ${meta?.effective_date ?? "Missing"} |`,
    `| Next Review Date | ${meta?.next_review_date ?? "Missing"} |`,
    `| Stale / Overdue | ${meta?.is_stale ? `YES — ${meta.stale_reason ?? "Missing review cycle"}` : "No"} |`,
    ``,
    `## Compliance Control Coverage (${policy.controlAssessments.length} controls)`,
    ``,
    `| Control ID | Framework | Status | Section | Gap / Action |`,
    `| --- | --- | --- | --- | --- |`,
    ...policy.controlAssessments.map(
      (a) =>
        `| \`${a.control.controlCode}\` | ${a.control.framework} | **${a.status}** | ${a.matchedSection ?? "—"} | ${(a.gapExplanation ?? "Covered").replace(/\|/g, "/")} |`,
    ),
    ``,
    `## Policy Contradictions (${policy.contradictionsAsSource.length})`,
    ``,
    ...(policy.contradictionsAsSource.length === 0
      ? ["No unresolved contradictions detected."]
      : policy.contradictionsAsSource.map(
          (c, i) =>
            `${i + 1}. **[${c.severity}] ${c.isCrossDocument ? `Cross-Document vs. ${c.targetPolicy.title}` : "Intra-Document"}** (NLI ${Math.round(c.nliScore * 100)}%)\n` +
            `   - **Conflict:** ${c.conflictSummary}\n` +
            `   - **Recommended Fix:** ${c.recommendedFix}`,
        )),
    ``,
    `## Prioritized 30 / 60 / 90-Day Remediation Roadmap`,
    ``,
    `### Days 1–30 (Critical Gaps & Quick Wins — ${quickWins.length})`,
    ...(quickWins.length === 0
      ? ["- None identified."]
      : quickWins.slice(0, 10).map((f) => `- **[${f.severity}] ${f.issueTitle}** — ${f.explanation}`)),
    ``,
    `### Days 31–60 (Moderate Operational Tightening — ${moderate.length})`,
    ...(moderate.length === 0
      ? ["- None identified."]
      : moderate.slice(0, 10).map((f) => `- **[${f.severity}] ${f.issueTitle}** — ${f.explanation}`)),
    ``,
    `### Days 61–90 (Structural Controls & Process Redesign — ${structural.length})`,
    ...(structural.length === 0
      ? ["- None identified."]
      : structural.slice(0, 10).map((f) => `- **[${f.severity}] ${f.issueTitle}** — ${f.explanation}`)),
    ``,
    `---`,
    ``,
    `> ${BUSINESS_AUDIT_DISCLAIMER.ro}`,
    `>`,
    `> ${BUSINESS_AUDIT_DISCLAIMER.en}`,
  ];

  return new NextResponse(mdLines.join("\n"), {
    status: 200,
    headers: {
      "Content-Type": "text/markdown; charset=utf-8",
      "Content-Disposition": `attachment; filename="${baseName}-executive-audit.md"`,
    },
  });
}
