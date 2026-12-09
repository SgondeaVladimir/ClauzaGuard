"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  GitBranch,
  GitCompareArrows,
  Lock,
  ShieldAlert,
  Table2,
  Trash2,
  Workflow,
} from "lucide-react";
import {
  COMPLIANCE_FRAMEWORK_META,
  POLICY_CATEGORY_META,
  type ComplianceFramework,
  type PolicyCategory,
} from "@clauzaguard/shared";
import {
  ComplianceMatrixTable,
  type ControlAssessmentViewItem,
} from "@/components/business/ComplianceMatrixTable";
import {
  ContradictionCompareCard,
  type ContradictionViewItem,
} from "@/components/business/ContradictionCompareCard";
import { GovernanceMetadataCard } from "@/components/business/GovernanceMetadataCard";
import { ReadinessGauge } from "@/components/business/ReadinessGauge";
import {
  RedlineDiffCard,
  type PolicyFindingItem,
} from "@/components/business/RedlineDiffCard";
import { VersionDiffPanel } from "@/components/business/VersionDiffPanel";
import type {
  BusinessGovernanceMetadata,
  BusinessSopFlowAudit,
} from "@/lib/business-ml-client";

const PolicyPdfViewer = dynamic(
  () =>
    import("@/components/business/PolicyPdfViewer").then(
      (mod) => mod.PolicyPdfViewer,
    ),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full min-h-[520px] items-center justify-center rounded-2xl border border-slate-300 bg-slate-200 text-xs text-slate-600">
        Initializing Corporate Policy PDF Viewer...
      </div>
    ),
  },
);

export interface PolicyAuditPayload {
  id: string;
  title: string;
  category: string;
  versionNumber: number;
  language: string;
  targetFrameworks: string[];
  status: string;
  readinessScore: number;
  complianceSubScore: number;
  claritySubScore: number;
  consistencySubScore: number;
  governanceSubScore: number;
  executiveSummary: string | null;
  secretsRedactedCount: number;
  fileStorageKey: string | null;
  metadata: BusinessGovernanceMetadata | null;
  sopFlowAudit: BusinessSopFlowAudit | null;
  parentPolicy: {
    id: string;
    title: string;
    versionNumber: number;
    readinessScore: number | null;
  } | null;
  childVersions: Array<{
    id: string;
    title: string;
    versionNumber: number;
    readinessScore: number | null;
  }>;
  findings: PolicyFindingItem[];
  controlAssessments: ControlAssessmentViewItem[];
  contradictions: ContradictionViewItem[];
}

type AuditTab = "OVERVIEW" | "FINDINGS" | "MATRIX" | "CONTRADICTIONS" | "DIFF";

export function PolicyAuditWorkspace({
  policy,
}: {
  policy: PolicyAuditPayload;
}) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialTabParam = searchParams.get("tab")?.toUpperCase();

  const [activeTab, setActiveTab] = useState<AuditTab>(() => {
    if (
      initialTabParam === "DIFF" ||
      initialTabParam === "FINDINGS" ||
      initialTabParam === "MATRIX" ||
      initialTabParam === "CONTRADICTIONS"
    ) {
      return initialTabParam;
    }
    return "OVERVIEW";
  });
  const [findingTypeFilter, setFindingTypeFilter] = useState<string>("ALL");
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(
    () => policy.findings[0]?.id ?? null,
  );
  const [contradictions, setContradictions] = useState<ContradictionViewItem[]>(
    policy.contradictions,
  );
  const [deleting, setDeleting] = useState(false);

  const openContradictionsCount = useMemo(
    () => contradictions.filter((c) => !c.resolved).length,
    [contradictions],
  );

  const filteredFindings = useMemo(() => {
    const sevRank = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };
    return [...policy.findings]
      .filter((f) =>
        findingTypeFilter === "ALL" ? true : f.findingType === findingTypeFilter,
      )
      .sort((a, b) => sevRank[a.severity] - sevRank[b.severity]);
  }, [policy.findings, findingTypeFilter]);

  function handleSelectFromPdf(findingId: string) {
    setSelectedFindingId(findingId);
    setActiveTab("FINDINGS");
    setTimeout(() => {
      const el = document.getElementById(`policy-finding-${findingId}`);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 60);
  }

  async function handleDeletePolicy() {
    const ok = window.confirm(
      "Permanently delete this corporate policy audit and shred the stored file from disk?",
    );
    if (!ok) return;
    setDeleting(true);
    try {
      const res = await fetch(`/api/business/policies/${policy.id}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error("Delete failed");
      router.push("/business/dashboard");
      router.refresh();
    } catch {
      setDeleting(false);
      alert("Could not delete policy. Please try again.");
    }
  }

  const gapCount = policy.controlAssessments.filter(
    (a) => a.status !== "COVERED",
  ).length;

  return (
    <div className="space-y-4">
      {/* Top Policy Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-300/80 bg-white px-5 py-3.5 shadow-2xs">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/business/dashboard"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-semibold text-slate-600 transition hover:bg-slate-50"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Library
          </Link>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="truncate text-base font-extrabold text-slate-900">
                {policy.title}
              </h1>
              <span className="rounded-md bg-slate-900 px-2 py-0.5 text-[10px] font-bold text-amber-300">
                v{policy.versionNumber}
              </span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span>
                {POLICY_CATEGORY_META[policy.category as PolicyCategory]?.label ??
                  policy.category}
              </span>
              <span>•</span>
              <span className="uppercase">{policy.language}</span>
              <span>•</span>
              <span className="inline-flex items-center gap-1 font-semibold text-sky-800">
                <Lock className="h-3 w-3" />
                {policy.secretsRedactedCount} secret/PII tokens scrubbed locally
              </span>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={`/api/business/policies/${policy.id}/export?format=xlsx`}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-bold text-white transition hover:bg-sky-700"
          >
            <Download className="h-3.5 w-3.5 text-emerald-400" />
            Export Matrix (.xlsx)
          </a>
          <a
            href={`/api/business/policies/${policy.id}/export?format=md`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
          >
            Report (.md)
          </a>
          <button
            type="button"
            disabled={deleting}
            onClick={() => void handleDeletePolicy()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 transition hover:bg-red-100 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {deleting ? "Shredding..." : "Delete & Shred"}
          </button>
        </div>
      </div>

      {/* 55% / 45% Split-Screen Policy Audit Workspace */}
      <div className="grid gap-5 lg:grid-cols-12 lg:h-[calc(100vh-15rem)]">
        {/* Left Pane (~55% -> 7 cols) */}
        <div className="min-h-[520px] lg:col-span-7 lg:h-full">
          <PolicyPdfViewer
            policyId={policy.id}
            hasStoredFile={Boolean(policy.fileStorageKey)}
            fileStorageKey={policy.fileStorageKey}
            title={policy.title}
            findings={policy.findings}
            selectedFindingId={selectedFindingId}
            onSelectFinding={handleSelectFromPdf}
          />
        </div>

        {/* Right Pane (~45% -> 5 cols) with 5 Enterprise Tabs */}
        <div className="flex flex-col overflow-hidden rounded-2xl border border-slate-300/80 bg-white shadow-xs lg:col-span-5 lg:h-full">
          {/* 5 Tab Navigation */}
          <div className="border-b border-slate-200 bg-slate-50 px-3 py-2.5">
            <div className="flex flex-wrap gap-1">
              {(
                [
                  ["OVERVIEW", "Overview", CheckCircle2, null],
                  ["FINDINGS", "Findings", ShieldAlert, policy.findings.length],
                  ["MATRIX", "Matrix", Table2, gapCount],
                  [
                    "CONTRADICTIONS",
                    "Conflicts",
                    GitCompareArrows,
                    openContradictionsCount,
                  ],
                  [
                    "DIFF",
                    policy.parentPolicy ? `v${policy.versionNumber} Diff` : "Versions",
                    GitBranch,
                    null,
                  ],
                ] as const
              ).map(([tabKey, label, Icon, badge]) => (
                <button
                  key={tabKey}
                  type="button"
                  onClick={() => setActiveTab(tabKey)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-bold transition ${
                    activeTab === tabKey
                      ? "bg-slate-900 text-white shadow-2xs"
                      : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  <Icon
                    className={`h-3.5 w-3.5 ${
                      activeTab === tabKey ? "text-sky-400" : "text-slate-400"
                    }`}
                  />
                  <span>{label}</span>
                  {typeof badge === "number" && (
                    <span
                      className={`rounded-full px-1.5 py-0.2 text-[10px] font-bold ${
                        activeTab === tabKey
                          ? "bg-sky-500/30 text-sky-200"
                          : "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {badge}
                    </span>
                  )}
                </button>
              ))}
            </div>
          </div>

          {/* Active Tab Content */}
          <div className="flex-1 space-y-4 overflow-y-auto p-4">
            {activeTab === "OVERVIEW" && (
              <>
                <ReadinessGauge
                  score={policy.readinessScore}
                  compliance={policy.complianceSubScore}
                  clarity={policy.claritySubScore}
                  consistency={policy.consistencySubScore}
                  governance={policy.governanceSubScore}
                  language={policy.language}
                />

                {/* Executive Summary */}
                <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                      Executive Audit Summary
                    </h2>
                    <div className="flex flex-wrap gap-1">
                      {policy.targetFrameworks.map((fw) => (
                        <span
                          key={fw}
                          className="rounded bg-sky-100 px-1.5 py-0.5 text-[10px] font-bold text-sky-900"
                        >
                          {COMPLIANCE_FRAMEWORK_META[fw as ComplianceFramework]
                            ?.shortLabel ?? fw}
                        </span>
                      ))}
                    </div>
                  </div>
                  <p className="text-xs leading-relaxed text-slate-700">
                    {policy.executiveSummary}
                  </p>
                </div>

                {/* Governance Hygiene */}
                <GovernanceMetadataCard
                  metadata={policy.metadata}
                  language={policy.language}
                />

                {/* SOP Procedural Resilience Card (when SOP/Runbook audited) */}
                {policy.sopFlowAudit && (
                  <div className="rounded-2xl border border-indigo-200 bg-indigo-50/40 p-4 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-indigo-950">
                        <Workflow className="h-4 w-4 text-indigo-700" />
                        SOP Operational Resilience
                      </div>
                      <span className="rounded-full bg-white px-2.5 py-0.5 text-xs font-extrabold text-indigo-900 ring-1 ring-indigo-200">
                        {policy.sopFlowAudit.procedural_score}/100
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                      {[
                        ["Entry Trigger", policy.sopFlowAudit.has_entry_criteria],
                        ["Exit Criteria (DoD)", policy.sopFlowAudit.has_exit_criteria],
                        [
                          "Escalation Fallback",
                          policy.sopFlowAudit.has_escalation_fallback,
                        ],
                        [
                          "Exception / Rollback",
                          policy.sopFlowAudit.has_exception_handling,
                        ],
                        [
                          "Handoff Channel",
                          policy.sopFlowAudit.has_defined_handoff_channel,
                        ],
                      ].map(([label, ok]) => (
                        <div
                          key={String(label)}
                          className={`rounded-lg px-2.5 py-1.5 font-semibold ${
                            ok
                              ? "bg-emerald-100/80 text-emerald-900"
                              : "bg-red-100/80 text-red-900"
                          }`}
                        >
                          {ok ? "✓" : "✗"} {label}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}

            {activeTab === "FINDINGS" && (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-1.5">
                  {[
                    ["ALL", `All (${policy.findings.length})`],
                    ["MISSING_SLA", "Missing SLA"],
                    ["MISSING_OWNER", "Missing Owner"],
                    ["AMBIGUOUS_VAGUE", "Weak Language"],
                    ["OUTDATED_REFERENCE", "Outdated Law"],
                    ["BROKEN_PROCESS_STEP", "SOP Logic"],
                  ].map(([k, lbl]) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setFindingTypeFilter(k)}
                      className={`rounded-lg px-2 py-1 text-[11px] font-semibold transition ${
                        findingTypeFilter === k
                          ? "bg-sky-700 text-white"
                          : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>

                {filteredFindings.length === 0 ? (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-6 text-center text-xs font-medium text-emerald-800">
                    No findings match this filter.
                  </div>
                ) : (
                  filteredFindings.map((f) => (
                    <RedlineDiffCard
                      key={f.id}
                      finding={f}
                      isSelected={selectedFindingId === f.id}
                      onSelect={() => setSelectedFindingId(f.id)}
                      language={policy.language}
                    />
                  ))
                )}
              </div>
            )}

            {activeTab === "MATRIX" && (
              <ComplianceMatrixTable
                policyId={policy.id}
                assessments={policy.controlAssessments}
                language={policy.language}
              />
            )}

            {activeTab === "CONTRADICTIONS" && (
              <div className="space-y-3">
                {contradictions.length === 0 ? (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-6 text-center text-xs font-medium text-emerald-800">
                    No intra-document or cross-document contradictions detected
                    for this policy.
                  </div>
                ) : (
                  contradictions.map((c) => (
                    <ContradictionCompareCard
                      key={c.id}
                      item={c}
                      language={policy.language}
                      onStatusChange={(cid, nextResolved) =>
                        setContradictions((prev) =>
                          prev.map((item) =>
                            item.id === cid
                              ? { ...item, resolved: nextResolved }
                              : item,
                          ),
                        )
                      }
                    />
                  ))
                )}
              </div>
            )}

            {activeTab === "DIFF" && (
              <VersionDiffPanel
                policyId={policy.id}
                versionNumber={policy.versionNumber}
                parentPolicy={policy.parentPolicy}
                childVersions={policy.childVersions}
                language={policy.language}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
