import { useState } from "react";
import {
  AlertTriangle,
  Building2,
  Check,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Eraser,
  ExternalLink,
  FileWarning,
  GitCompareArrows,
  Loader2,
  ScanSearch,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import {
  COMPLIANCE_FRAMEWORKS,
  getReadinessBand,
  POLICY_CATEGORIES,
  type ComplianceFramework,
  type PolicyCategory,
} from "@clauzaguard/shared";
import type { ExtensionBusinessAnalyzeResponse } from "../types";

const FRAMEWORK_LABELS: Record<ComplianceFramework, string> = {
  SOP_QUALITY: "SOP Quality",
  NIS2_RO: "NIS2 RO",
  ISO_27001_2022: "ISO 27001:2022",
  GDPR_CORP: "GDPR Corp",
  CODUL_MUNCII_RO: "Codul Muncii RO",
};

const CATEGORY_LABELS: Record<PolicyCategory, string> = {
  PROCEDURE_SOP: "SOP / Operational Procedure",
  IT_SECURITY_POLICY: "IT Security Policy",
  INCIDENT_RUNBOOK: "Incident Response Runbook",
  HR_INTERNAL_REGULATION: "HR / Regulament Intern",
  PRIVACY_GDPR_POLICY: "Privacy / GDPR Policy",
  VENDOR_SUPPLY_CHAIN_POLICY: "Vendor / Supply Chain Policy",
  GENERAL_GOVERNANCE: "General Governance Policy",
};

interface BusinessModePanelProps {
  apiBaseUrl: string;
  authenticated: boolean;
  scanning: boolean;
  error: string | null;
  result: ExtensionBusinessAnalyzeResponse | null;
  highlightedCount: number;
  category: string;
  onCategoryChange: (next: string) => void;
  selectedFrameworks: ComplianceFramework[];
  onToggleFramework: (fw: ComplianceFramework) => void;
  onScan: () => void;
  onClearHighlights: () => void;
  onScrollToClause: (clauseIndex: number) => void;
}

const SEVERITY_STYLES: Record<string, string> = {
  CRITICAL: "bg-red-100 text-red-800 border-red-200",
  HIGH: "bg-orange-100 text-orange-800 border-orange-200",
  MEDIUM: "bg-amber-100 text-amber-800 border-amber-200",
  LOW: "bg-sky-100 text-sky-800 border-sky-200",
};

const STATUS_STYLES: Record<string, string> = {
  COVERED: "bg-emerald-100 text-emerald-800",
  PARTIAL: "bg-amber-100 text-amber-800",
  MISSING: "bg-red-100 text-red-800",
  CONFLICTING: "bg-rose-100 text-rose-900",
};

export function BusinessModePanel({
  apiBaseUrl,
  authenticated,
  scanning,
  error,
  result,
  highlightedCount,
  category,
  onCategoryChange,
  selectedFrameworks,
  onToggleFramework,
  onScan,
  onClearHighlights,
  onScrollToClause,
}: BusinessModePanelProps) {
  const [tab, setTab] = useState<
    "FINDINGS" | "CONTROLS" | "CONFLICTS" | "HYGIENE"
  >("FINDINGS");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  function copyText(key: string, value: string) {
    void navigator.clipboard.writeText(value);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1600);
  }

  const readinessBand = result ? getReadinessBand(result.readiness_score) : null;
  const gapCount = result
    ? result.control_assessments.filter((c) => c.status !== "COVERED").length
    : 0;

  const sortedControls = result
    ? [...result.control_assessments].sort((a, b) => {
        const rank: Record<string, number> = {
          CONFLICTING: 0,
          MISSING: 1,
          PARTIAL: 2,
          COVERED: 3,
        };
        return (rank[a.status] ?? 2) - (rank[b.status] ?? 2);
      })
    : [];

  return (
    <div className="space-y-4">
      {/* Wiki Policy / SOP Audit Controls */}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-sky-700">
            <Building2 className="h-3.5 w-3.5" />
            Internal Wiki &amp; SOP Audit
          </span>
          <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-sky-700">
            Notion · Confluence · SharePoint
          </span>
        </div>

        <div>
          <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-500">
            Policy / SOP Category
          </label>
          <select
            value={category}
            onChange={(e) => onCategoryChange(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800"
          >
            <option value="AUTO">Auto-Detect from Wiki Page</option>
            {POLICY_CATEGORIES.map((val) => (
              <option key={val} value={val}>
                {CATEGORY_LABELS[val]}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-500">
            Target Compliance Frameworks
          </label>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {COMPLIANCE_FRAMEWORKS.map((fw) => {
              const active = selectedFrameworks.includes(fw);
              return (
                <button
                  key={fw}
                  type="button"
                  onClick={() => onToggleFramework(fw)}
                  className={`rounded-lg border px-2 py-1 text-[10px] font-bold transition ${
                    active
                      ? "border-sky-600 bg-sky-600 text-white shadow-2xs"
                      : "border-slate-200 bg-slate-50 text-slate-600 hover:border-slate-300"
                  }`}
                >
                  {FRAMEWORK_LABELS[fw]}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex gap-2">
          <button
            type="button"
            disabled={scanning || !authenticated}
            onClick={onScan}
            className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white shadow-xs transition hover:bg-slate-800 disabled:opacity-50"
          >
            {scanning ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Auditing Wiki Policy...
              </>
            ) : (
              <>
                <ScanSearch className="h-4 w-4 text-sky-400" />
                Audit This Wiki Page
              </>
            )}
          </button>

          {highlightedCount > 0 && (
            <button
              type="button"
              onClick={onClearHighlights}
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
              title="Remove DOM highlights"
            >
              <Eraser className="h-3.5 w-3.5" />
              Clear
            </button>
          )}
        </div>
      </section>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
          {error}
        </div>
      )}

      {/* Business Audit Results */}
      {result && (
        <div className="space-y-3">
          {/* Compact Audit Readiness Gauge Card */}
          <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                  Audit Readiness Score
                </p>
                <div className="mt-0.5 flex items-baseline gap-1.5">
                  <span className="text-3xl font-extrabold text-slate-900">
                    {result.readiness_score}
                  </span>
                  <span className="text-xs font-medium text-slate-400">
                    / 100
                  </span>
                </div>
              </div>

              <span
                className={`rounded-full px-3 py-1 text-xs font-bold ring-1 ${
                  readinessBand === "AUDIT_READY"
                    ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                    : readinessBand === "MODERATE_GAPS"
                      ? "bg-amber-50 text-amber-800 ring-amber-200"
                      : "bg-red-50 text-red-700 ring-red-200"
                }`}
              >
                {readinessBand === "AUDIT_READY"
                  ? "Audit Ready"
                  : readinessBand === "MODERATE_GAPS"
                    ? "Moderate Gaps"
                    : "Critical Gaps"}
              </span>
            </div>

            {/* 4 Weighted Sub-Score Bars */}
            <div className="grid grid-cols-2 gap-2">
              {[
                { label: "Compliance (45%)", val: result.sub_scores.compliance },
                { label: "Clarity (25%)", val: result.sub_scores.clarity },
                { label: "Consistency (15%)", val: result.sub_scores.consistency },
                { label: "Governance (15%)", val: result.sub_scores.governance },
              ].map((s) => (
                <div
                  key={s.label}
                  className="rounded-lg border border-slate-100 bg-slate-50 px-2.5 py-1.5"
                >
                  <div className="flex items-center justify-between text-[10px] font-semibold text-slate-600">
                    <span>{s.label}</span>
                    <span className="font-bold text-slate-900">{s.val}</span>
                  </div>
                  <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                    <div
                      className={`h-full rounded-full ${
                        s.val >= 80
                          ? "bg-emerald-500"
                          : s.val >= 55
                            ? "bg-amber-500"
                            : "bg-red-500"
                      }`}
                      style={{ width: `${Math.min(100, Math.max(4, s.val))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>

            <p className="text-xs leading-relaxed text-slate-700">
              {result.executive_summary}
            </p>

            <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
              <span className="rounded-md bg-orange-100 px-2 py-0.5 font-bold text-orange-800">
                {result.findings.length} Findings
              </span>
              <span className="rounded-md bg-red-100 px-2 py-0.5 font-bold text-red-700">
                {gapCount} Control Gaps
              </span>
              <span className="rounded-md bg-indigo-100 px-2 py-0.5 font-bold text-indigo-800">
                {result.contradictions.length} Conflicts
              </span>
              {result.secrets_redacted_count > 0 && (
                <span className="rounded-md bg-emerald-100 px-2 py-0.5 font-bold text-emerald-800">
                  {result.secrets_redacted_count} Secrets Masked
                </span>
              )}
              <span className="rounded-md bg-slate-100 px-2 py-0.5 font-medium text-slate-600">
                {highlightedCount} highlighted
              </span>
            </div>

            <button
              type="button"
              onClick={() =>
                chrome.tabs.create({
                  url: `${apiBaseUrl}/business/policies/${result.policyId}`,
                })
              }
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-sky-200 bg-sky-50 px-3 py-2 text-xs font-semibold text-sky-900 hover:bg-sky-100"
            >
              Open Full Split-Screen Audit &amp; .xlsx Export
              <ExternalLink className="h-3.5 w-3.5" />
            </button>
          </section>

          {/* 4 Compact Business Tabs */}
          <div className="flex flex-wrap rounded-xl border border-slate-200 bg-white p-1 text-[11px] font-semibold">
            {(
              [
                ["FINDINGS", `Findings (${result.findings.length})`],
                ["CONTROLS", `Controls (${gapCount})`],
                ["CONFLICTS", `Conflicts (${result.contradictions.length})`],
                ["HYGIENE", "Hygiene"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={`flex-1 rounded-lg px-2 py-1 text-center transition ${
                  tab === key
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Tab 1: Findings */}
          {tab === "FINDINGS" && (
            <div className="space-y-2.5">
              {result.findings.length === 0 ? (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-center text-xs text-emerald-800">
                  No ambiguity, governance, or SLA defects detected on this wiki
                  page.
                </div>
              ) : (
                result.findings.map((f, idx) => (
                  <article
                    key={`${f.finding_type}-${f.statement_index ?? idx}-${idx}`}
                    onClick={() => {
                      if (typeof f.statement_index === "number") {
                        onScrollToClause(f.statement_index);
                      }
                    }}
                    className={`rounded-xl border border-slate-200 bg-white p-3.5 space-y-2 transition ${
                      typeof f.statement_index === "number"
                        ? "cursor-pointer hover:border-sky-400"
                        : ""
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold ${
                          SEVERITY_STYLES[f.severity] ?? SEVERITY_STYLES.MEDIUM
                        }`}
                      >
                        {f.severity === "CRITICAL" ? (
                          <ShieldAlert className="h-3 w-3" />
                        ) : (
                          <AlertTriangle className="h-3 w-3" />
                        )}
                        {f.severity}
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                        {f.finding_type.replaceAll("_", " ")}
                      </span>
                    </div>

                    <h4 className="text-xs font-bold text-slate-900">
                      {f.issue_title}
                    </h4>
                    <p className="text-[11px] leading-relaxed text-slate-600">
                      {f.explanation}
                    </p>

                    {f.cited_control_code && (
                      <span className="inline-flex items-center gap-1 rounded-md bg-sky-50 px-2 py-0.5 text-[10px] font-bold text-sky-800">
                        <ClipboardCheck className="h-2.5 w-2.5" />
                        {f.cited_control_code}
                      </span>
                    )}

                    {f.suggested_rewrite && (
                      <div className="rounded-lg bg-emerald-50/70 p-2.5">
                        <div className="flex items-center justify-between">
                          <span className="text-[10px] font-bold text-emerald-800">
                            Audit-Ready Rewrite
                          </span>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              copyText(`f-${idx}`, f.suggested_rewrite ?? "");
                            }}
                            className="inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-700"
                          >
                            {copiedKey === `f-${idx}` ? (
                              <>
                                <Check className="h-3 w-3" /> Copied
                              </>
                            ) : (
                              <>
                                <Copy className="h-3 w-3" /> Copy
                              </>
                            )}
                          </button>
                        </div>
                        <p className="mt-1 text-[11px] leading-snug text-slate-700">
                          {f.suggested_rewrite}
                        </p>
                      </div>
                    )}

                    {f.original_text && (
                      <p className="line-clamp-2 text-[10px] italic text-slate-400">
                        &ldquo;{f.original_text}&rdquo;
                      </p>
                    )}
                  </article>
                ))
              )}
            </div>
          )}

          {/* Tab 2: Control Coverage Matrix */}
          {tab === "CONTROLS" && (
            <div className="space-y-2.5">
              {sortedControls.map((ctrl) => (
                <article
                  key={ctrl.control_code}
                  className="rounded-xl border border-slate-200 bg-white p-3 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[10px] font-bold text-sky-800">
                      {ctrl.control_code}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        STATUS_STYLES[ctrl.status] ?? STATUS_STYLES.MISSING
                      }`}
                    >
                      {ctrl.status}
                    </span>
                  </div>
                  <h4 className="text-xs font-bold text-slate-900">
                    {ctrl.control_title}
                  </h4>
                  <p className="text-[10px] text-slate-500">
                    {ctrl.framework} · {ctrl.statutory_reference}
                  </p>
                  {ctrl.gap_explanation && ctrl.status !== "COVERED" && (
                    <p className="text-[11px] leading-snug text-slate-600">
                      {ctrl.gap_explanation}
                    </p>
                  )}
                  {ctrl.drafted_clause && ctrl.status !== "COVERED" && (
                    <div className="rounded-lg bg-sky-50/70 p-2">
                      <div className="flex items-center justify-between">
                        <span className="text-[10px] font-bold text-sky-900">
                          Insert-Ready Clause
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            copyText(
                              `ctrl-${ctrl.control_code}`,
                              ctrl.drafted_clause ?? "",
                            )
                          }
                          className="inline-flex items-center gap-1 text-[10px] font-semibold text-sky-700"
                        >
                          {copiedKey === `ctrl-${ctrl.control_code}` ? (
                            <>
                              <Check className="h-3 w-3" /> Copied
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" /> Copy
                            </>
                          )}
                        </button>
                      </div>
                      <p className="mt-1 line-clamp-4 text-[11px] leading-snug text-slate-700">
                        {ctrl.drafted_clause}
                      </p>
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}

          {/* Tab 3: Contradictions */}
          {tab === "CONFLICTS" && (
            <div className="space-y-2.5">
              {result.contradictions.length === 0 ? (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-center text-xs text-emerald-800">
                  <CheckCircle2 className="mx-auto mb-1 h-4 w-4 text-emerald-600" />
                  No intra- or cross-document contradictions detected in your
                  workspace.
                </div>
              ) : (
                result.contradictions.map((c, idx) => (
                  <article
                    key={`c-${idx}`}
                    className="rounded-xl border border-rose-200 bg-white p-3.5 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-bold text-rose-800">
                        <GitCompareArrows className="h-3 w-3" />
                        {c.is_cross_document
                          ? `Cross-Doc vs. ${c.target_policy_title ?? "Policy"}`
                          : "Intra-Document"}
                      </span>
                      <span className="text-[10px] font-bold text-slate-500">
                        NLI {Math.round(c.nli_score * 100)}%
                      </span>
                    </div>
                    <p className="text-xs font-semibold text-slate-900">
                      {c.conflict_summary}
                    </p>
                    <div className="space-y-1 text-[11px]">
                      <div className="rounded-lg bg-red-50/70 p-2 text-slate-700">
                        <span className="font-bold text-red-800">Page: </span>
                        {c.source_excerpt}
                      </div>
                      <div className="rounded-lg bg-amber-50/70 p-2 text-slate-700">
                        <span className="font-bold text-amber-800">
                          {c.is_cross_document
                            ? `${c.target_policy_title ?? "Other Policy"}: `
                            : "Conflicting Rule: "}
                        </span>
                        {c.target_excerpt}
                      </div>
                    </div>
                    <p className="text-[11px] font-medium text-emerald-800">
                      Fix: {c.recommended_fix}
                    </p>
                  </article>
                ))
              )}
            </div>
          )}

          {/* Tab 4: Governance Hygiene */}
          {tab === "HYGIENE" && (
            <section className="rounded-xl border border-slate-200 bg-white p-3.5 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 font-bold text-slate-800">
                  <ShieldCheck className="h-4 w-4 text-sky-600" />
                  Governance Metadata
                </span>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-700">
                  {result.governance_metadata.governance_score}/100
                </span>
              </div>

              {result.governance_metadata.is_stale && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-900">
                  <FileWarning className="mr-1 inline h-3.5 w-3.5" />
                  Stale / Overdue:{" "}
                  {result.governance_metadata.stale_reason ??
                    "Missing or outdated review date."}
                </div>
              )}

              {result.governance_metadata.outdated_reference_labels.length >
                0 && (
                <div className="rounded-lg border border-red-200 bg-red-50 p-2 text-[11px] text-red-800">
                  <strong>Repealed Laws / Standards:</strong>{" "}
                  {result.governance_metadata.outdated_reference_labels.join(
                    ", ",
                  )}
                </div>
              )}

              <dl className="grid grid-cols-2 gap-2 text-[11px]">
                {[
                  ["Owner", result.governance_metadata.owner],
                  ["Approver", result.governance_metadata.approver],
                  ["Version", result.governance_metadata.version],
                  ["Document ID", result.governance_metadata.document_id],
                  ["Effective Date", result.governance_metadata.effective_date],
                  ["Next Review", result.governance_metadata.next_review_date],
                ].map(([label, val]) => (
                  <div
                    key={label}
                    className="rounded-lg border border-slate-100 bg-slate-50 p-2"
                  >
                    <dt className="text-[10px] font-semibold uppercase text-slate-400">
                      {label}
                    </dt>
                    <dd
                      className={`mt-0.5 font-semibold ${
                        val ? "text-slate-900" : "text-red-600"
                      }`}
                    >
                      {val || "Missing"}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
