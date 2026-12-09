"use client";

import { useMemo, useState } from "react";
import {
  AlertOctagon,
  Check,
  CheckCircle2,
  Copy,
  Download,
  FileSpreadsheet,
  Loader2,
  Sparkles,
  XCircle,
} from "lucide-react";
import {
  COMPLIANCE_FRAMEWORK_META,
  type ComplianceFramework,
} from "@clauzaguard/shared";

export interface ControlAssessmentViewItem {
  id: string;
  status: "COVERED" | "PARTIAL" | "MISSING" | "CONFLICTING";
  matchedSection: string | null;
  matchedStatementIndex: number | null;
  evidenceSnippet: string | null;
  gapExplanation: string | null;
  draftedClause: string | null;
  control: {
    id: string;
    framework: string;
    controlCode: string;
    title: string;
    category: string;
    statutoryReference: string;
    mandatoryCriteria: string[];
  };
}

interface ComplianceMatrixTableProps {
  policyId: string;
  assessments: ControlAssessmentViewItem[];
  language?: string;
}

const STATUS_BADGE: Record<ControlAssessmentViewItem["status"], string> = {
  COVERED: "bg-emerald-100 text-emerald-800 ring-emerald-200",
  PARTIAL: "bg-amber-100 text-amber-900 ring-amber-200",
  MISSING: "bg-red-100 text-red-800 ring-red-200",
  CONFLICTING: "bg-rose-200 text-rose-950 ring-rose-300",
};

export function ComplianceMatrixTable({
  policyId,
  assessments: initialAssessments,
  language = "ro",
}: ComplianceMatrixTableProps) {
  const isRo = language === "ro";
  const [assessments, setAssessments] =
    useState<ControlAssessmentViewItem[]>(initialAssessments);
  const [frameworkFilter, setFrameworkFilter] = useState<string>("ALL");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [openDraftCode, setOpenDraftCode] = useState<string | null>(null);
  const [draftingCode, setDraftingCode] = useState<string | null>(null);
  const [copiedCode, setCopiedCode] = useState<string | null>(null);
  const [draftError, setDraftError] = useState<string | null>(null);

  const frameworks = useMemo(
    () => Array.from(new Set(assessments.map((a) => a.control.framework))),
    [assessments],
  );

  const filtered = useMemo(() => {
    const rank = { CONFLICTING: 0, MISSING: 1, PARTIAL: 2, COVERED: 3 };
    return assessments
      .filter((a) =>
        frameworkFilter === "ALL" ? true : a.control.framework === frameworkFilter,
      )
      .filter((a) => (statusFilter === "ALL" ? true : a.status === statusFilter))
      .sort((a, b) => rank[a.status] - rank[b.status]);
  }, [assessments, frameworkFilter, statusFilter]);

  async function handleGenerateDraft(item: ControlAssessmentViewItem) {
    setDraftError(null);
    setOpenDraftCode(item.control.controlCode);
    setDraftingCode(item.control.controlCode);
    try {
      const res = await fetch(`/api/business/policies/${policyId}/draft-control`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          controlCode: item.control.controlCode,
          language: isRo ? "ro" : "en",
        }),
      });
      const data = (await res.json()) as {
        drafted_clause?: string;
        error?: string;
      };
      if (!res.ok || !data.drafted_clause) {
        throw new Error(data.error || "Failed to draft missing clause.");
      }
      setAssessments((prev) =>
        prev.map((a) =>
          a.control.controlCode === item.control.controlCode
            ? { ...a, draftedClause: data.drafted_clause ?? a.draftedClause }
            : a,
        ),
      );
    } catch (err) {
      setDraftError(
        err instanceof Error ? err.message : "Could not draft missing clause.",
      );
    } finally {
      setDraftingCode(null);
    }
  }

  async function handleCopyDraft(code: string, text: string) {
    await navigator.clipboard.writeText(text);
    setCopiedCode(code);
    setTimeout(() => setCopiedCode(null), 1800);
  }

  return (
    <div className="space-y-3">
      {/* Export Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-900 px-3.5 py-2.5 text-white">
        <div className="flex items-center gap-2 text-xs font-bold">
          <FileSpreadsheet className="h-4 w-4 text-sky-400" />
          <span>
            {isRo ? "Matrice de Conformitate" : "Compliance Mapping Matrix"} (
            {assessments.length})
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <a
            href={`/api/business/policies/${policyId}/export?format=xlsx`}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-2.5 py-1 text-[11px] font-bold text-slate-950 transition hover:bg-emerald-400"
          >
            <Download className="h-3 w-3" />
            Export .xlsx
          </a>
          <a
            href={`/api/business/policies/${policyId}/export?format=csv`}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-100 transition hover:bg-slate-700"
          >
            CSV
          </a>
          <a
            href={`/api/business/policies/${policyId}/export?format=md`}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-100 transition hover:bg-slate-700"
          >
            Report .md
          </a>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1">
          <button
            type="button"
            onClick={() => setFrameworkFilter("ALL")}
            className={`rounded-lg px-2 py-1 text-[11px] font-semibold ${
              frameworkFilter === "ALL"
                ? "bg-slate-900 text-white"
                : "border border-slate-200 bg-white text-slate-600"
            }`}
          >
            All Frameworks
          </button>
          {frameworks.map((fw) => (
            <button
              key={fw}
              type="button"
              onClick={() => setFrameworkFilter(fw)}
              className={`rounded-lg px-2 py-1 text-[11px] font-semibold ${
                frameworkFilter === fw
                  ? "bg-sky-700 text-white"
                  : "border border-slate-200 bg-white text-slate-600"
              }`}
            >
              {COMPLIANCE_FRAMEWORK_META[fw as ComplianceFramework]?.shortLabel ??
                fw}
            </button>
          ))}
        </div>

        <select
          aria-label="Filter controls by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700"
        >
          <option value="ALL">All Statuses</option>
          <option value="CONFLICTING">Conflicting</option>
          <option value="MISSING">Missing</option>
          <option value="PARTIAL">Partial</option>
          <option value="COVERED">Covered</option>
        </select>
      </div>

      {draftError && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
          {draftError}
        </div>
      )}

      {/* Control Cards */}
      <div className="space-y-2.5">
        {filtered.map((item) => {
          const titleParts = item.control.title.split(" / ");
          const localizedTitle = isRo
            ? titleParts[0]
            : titleParts[titleParts.length - 1];
          const isGap = item.status !== "COVERED";
          const isOpen = openDraftCode === item.control.controlCode;
          const isLoading = draftingCode === item.control.controlCode;

          return (
            <article
              key={item.id}
              className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-2xs space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ring-1 ${STATUS_BADGE[item.status]}`}
                  >
                    {item.status === "COVERED" ? (
                      <CheckCircle2 className="h-3 w-3" />
                    ) : item.status === "CONFLICTING" ? (
                      <AlertOctagon className="h-3 w-3" />
                    ) : (
                      <XCircle className="h-3 w-3" />
                    )}
                    {item.status}
                  </span>
                  <span className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-sky-300">
                    {item.control.controlCode}
                  </span>
                </div>
                <span className="text-[10px] font-medium text-slate-500">
                  {item.control.statutoryReference}
                </span>
              </div>

              <h4 className="text-xs font-bold text-slate-900">
                {localizedTitle}
              </h4>

              {item.matchedSection && (
                <p className="text-[11px] font-semibold text-sky-800">
                  {isRo ? "Secțiune identificată:" : "Matched section:"} §{" "}
                  {item.matchedSection}
                </p>
              )}

              {item.evidenceSnippet && (
                <p className="rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] italic text-slate-600">
                  &ldquo;{item.evidenceSnippet}&rdquo;
                </p>
              )}

              {item.gapExplanation && (
                <p className="text-xs leading-relaxed text-slate-700">
                  {item.gapExplanation}
                </p>
              )}

              {/* Draft Missing Clause action */}
              {isGap && (
                <div className="pt-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={isLoading}
                      onClick={() => void handleGenerateDraft(item)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-sky-700 px-2.5 py-1.5 text-[11px] font-bold text-white transition hover:bg-sky-800 disabled:opacity-50"
                    >
                      {isLoading ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Sparkles className="h-3.5 w-3.5 text-amber-300" />
                      )}
                      {isRo ? "Redactează Clauză Lipsă" : "Draft Missing Clause"}
                    </button>

                    {item.draftedClause && (
                      <button
                        type="button"
                        onClick={() =>
                          setOpenDraftCode(
                            isOpen ? null : item.control.controlCode,
                          )
                        }
                        className="text-[11px] font-semibold text-sky-800 hover:underline"
                      >
                        {isOpen
                          ? isRo
                            ? "Ascunde textul propus"
                            : "Hide drafted clause"
                          : isRo
                            ? "Vezi clauza propusă"
                            : "View drafted clause"}
                      </button>
                    )}
                  </div>

                  {isOpen && item.draftedClause && (
                    <div className="mt-2.5 rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="text-[10px] font-bold uppercase tracking-wide text-emerald-900">
                          {isRo
                            ? "Subsecțiune Gata de Inserat"
                            : "Insert-Ready Policy Subsection"}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            void handleCopyDraft(
                              item.control.controlCode,
                              item.draftedClause!,
                            )
                          }
                          className="inline-flex items-center gap-1 rounded-md bg-white px-2 py-0.5 text-[11px] font-semibold text-emerald-800 ring-1 ring-emerald-200"
                        >
                          {copiedCode === item.control.controlCode ? (
                            <>
                              <Check className="h-3 w-3" />
                              {isRo ? "Copiat" : "Copied"}
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" />
                              {isRo ? "Copiază" : "Copy"}
                            </>
                          )}
                        </button>
                      </div>
                      <pre className="whitespace-pre-wrap rounded-lg bg-white p-2.5 font-sans text-xs leading-relaxed text-slate-800 ring-1 ring-emerald-100">
                        {item.draftedClause}
                      </pre>
                    </div>
                  )}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
