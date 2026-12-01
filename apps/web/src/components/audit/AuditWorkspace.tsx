"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CalendarClock,
  FileWarning,
  Lock,
  Mail,
  Printer,
  Trash2,
} from "lucide-react";
import type { DeadlineRadar, OmissionAudit } from "@clauzaguard/shared";
import {
  ActionDraftModal,
  type ActionDraftKind,
  type SavedActionDraftItem,
} from "@/components/actions/ActionDraftModal";
import {
  CitationModal,
  type LawCitationItem,
} from "@/components/audit/CitationModal";
import {
  ClauseCard,
  type AuditClauseItem,
} from "@/components/audit/ClauseCard";
import { DeadlineRadarPanel } from "@/components/audit/DeadlineRadarPanel";
import { MissingProtectionsPanel } from "@/components/audit/MissingProtectionsPanel";
import { RiskGauge } from "@/components/audit/RiskGauge";

const ContractPdfViewer = dynamic(
  () =>
    import("@/components/pdf/ContractPdfViewer").then(
      (mod) => mod.ContractPdfViewer,
    ),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full min-h-[520px] items-center justify-center rounded-2xl border border-slate-200 bg-slate-100 text-sm text-slate-500">
        Initializing PDF viewer...
      </div>
    ),
  },
);

export interface AuditDocumentPayload {
  id: string;
  title: string;
  source: "PDF_UPLOAD" | "IMAGE_UPLOAD" | "EXTENSION_WEB" | "PASTE_TEXT";
  contractType: string;
  language: string;
  status: string;
  riskScore: number | null;
  executiveSummary: string | null;
  totalClauses: number;
  abusiveCount: number;
  cautionCount: number;
  piiRedactedCount: number;
  omissionAudit?: OmissionAudit | null;
  deadlineRadar?: DeadlineRadar | null;
  hasStoredFile: boolean;
  errorMessage: string | null;
  createdAt: string;
  savedDrafts?: SavedActionDraftItem[];
  clauses: AuditClauseItem[];
}

type FilterTab = "ALL" | "ABUSIVE" | "CAUTION" | "MISSING" | "DEADLINES" | "SAFE";

export function AuditWorkspace({
  document: doc,
}: {
  document: AuditDocumentPayload;
}) {
  const router = useRouter();
  const [filter, setFilter] = useState<FilterTab>("ALL");
  const [savedDrafts, setSavedDrafts] = useState<SavedActionDraftItem[]>(
    doc.savedDrafts ?? [],
  );
  const [selectedClauseId, setSelectedClauseId] = useState<string | null>(
    () =>
      doc.clauses.find((c) => c.severity === "ABUSIVE")?.id ??
      doc.clauses.find((c) => c.severity === "CAUTION")?.id ??
      null,
  );
  const [activeCitation, setActiveCitation] = useState<LawCitationItem | null>(
    null,
  );
  const [actionDraftKind, setActionDraftKind] =
    useState<ActionDraftKind | null>(null);
  const [deleting, setDeleting] = useState(false);

  const filteredClauses = useMemo(() => {
    const ordered = [...doc.clauses].sort((a, b) => {
      const rank = { ABUSIVE: 0, CAUTION: 1, SAFE: 2 };
      if (rank[a.severity] !== rank[b.severity]) {
        return rank[a.severity] - rank[b.severity];
      }
      return a.clauseIndex - b.clauseIndex;
    });
    if (filter === "ALL") return ordered;
    if (filter === "MISSING" || filter === "DEADLINES") return [];
    return ordered.filter((c) => c.severity === filter);
  }, [doc.clauses, filter]);

  function handleSelectFromPdf(clauseId: string) {
    setSelectedClauseId(clauseId);
    const clause = doc.clauses.find((c) => c.id === clauseId);
    if (clause && filter !== "ALL" && filter !== clause.severity) {
      setFilter("ALL");
    }
    setTimeout(() => {
      const el = document.getElementById(`clause-card-${clauseId}`);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 60);
  }

  async function handleDeleteAndShred() {
    const confirmed = window.confirm(
      "Permanently delete this audit report and shred the uploaded contract file from disk? This action cannot be undone.",
    );
    if (!confirmed) return;

    setDeleting(true);
    try {
      const res = await fetch(`/api/documents/${doc.id}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        throw new Error("Failed to delete document.");
      }
      router.push("/dashboard");
      router.refresh();
    } catch {
      setDeleting(false);
      alert("Could not delete document. Please try again.");
    }
  }

  const safeCount = Math.max(
    0,
    doc.totalClauses - doc.abusiveCount - doc.cautionCount,
  );
  const missingCount = doc.omissionAudit?.missing_count ?? 0;
  const deadlinesCount = doc.deadlineRadar?.deadlines.length ?? 0;

  return (
    <div className="space-y-4">
      {/* Top Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-5 py-3.5 shadow-2xs">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-semibold text-slate-600 transition hover:bg-slate-50"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Dashboard
          </Link>
          <div className="min-w-0">
            <h1 className="truncate text-base font-bold text-slate-900">
              {doc.title}
            </h1>
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              <span>{doc.contractType.replaceAll("_", " ")}</span>
              <span>•</span>
              <span className="uppercase">{doc.language}</span>
              <span>•</span>
              <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                <Lock className="h-3 w-3" />
                {doc.piiRedactedCount} PII token
                {doc.piiRedactedCount === 1 ? "" : "s"} masked locally
              </span>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
          >
            <Printer className="h-3.5 w-3.5" />
            Print / Save PDF
          </button>

          <button
            type="button"
            disabled={deleting}
            onClick={() => void handleDeleteAndShred()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 transition hover:bg-red-100 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {deleting ? "Shredding..." : "Delete Document & Shred Data"}
          </button>
        </div>
      </div>

      {/* Low OCR Quality Warning (Section 10 Guardrail) */}
      {doc.errorMessage && (
        <div className="flex items-center gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
          <span>{doc.errorMessage}</span>
        </div>
      )}

      {/* 60% / 40% Split-Screen Workspace */}
      <div className="grid gap-5 lg:grid-cols-12 lg:h-[calc(100vh-14rem)]">
        {/* Left Pane (60% -> 7 cols) */}
        <div className="min-h-[520px] lg:col-span-7 lg:h-full">
          <ContractPdfViewer
            documentId={doc.id}
            source={doc.source}
            hasStoredFile={doc.hasStoredFile}
            filename={doc.title}
            clauses={doc.clauses}
            selectedClauseId={selectedClauseId}
            onSelectClause={handleSelectFromPdf}
          />
        </div>

        {/* Right Pane (40% -> 5 cols) */}
        <div className="flex flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs lg:col-span-5 lg:h-full">
          {/* Risk Gauge + Summary Header */}
          <div className="border-b border-slate-200 bg-slate-50/70 p-5">
            <div className="flex flex-col items-center gap-4 sm:flex-row sm:items-start">
              <div className="shrink-0">
                <RiskGauge
                  score={doc.riskScore ?? 0}
                  language={doc.language}
                />
              </div>
              <div className="min-w-0 flex-1 space-y-2 text-center sm:text-left">
                <h2 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  Executive Summary
                </h2>
                <p className="text-xs leading-relaxed text-slate-700">
                  {doc.executiveSummary ||
                    "Audit completed. Click any clause below to inspect its statutory grounding."}
                </p>
                <div className="flex flex-wrap justify-center gap-2 pt-1 sm:justify-start">
                  <span className="rounded-md bg-red-100 px-2 py-0.5 text-[11px] font-bold text-red-700">
                    {doc.abusiveCount} Red Flags
                  </span>
                  <span className="rounded-md bg-amber-100 px-2 py-0.5 text-[11px] font-bold text-amber-800">
                    {doc.cautionCount} Cautions
                  </span>
                  {doc.omissionAudit && (
                    <span className="rounded-md bg-indigo-100 px-2 py-0.5 text-[11px] font-bold text-indigo-800">
                      {missingCount} Missing
                    </span>
                  )}
                  {doc.deadlineRadar && deadlinesCount > 0 && (
                    <span className="rounded-md bg-sky-100 px-2 py-0.5 text-[11px] font-bold text-sky-800">
                      {deadlinesCount} Deadlines
                    </span>
                  )}
                  <span className="rounded-md bg-emerald-100 px-2 py-0.5 text-[11px] font-bold text-emerald-700">
                    {safeCount} Safe
                  </span>
                </div>
              </div>
            </div>

            {/* Filter Pills */}
            <div className="mt-4 flex flex-wrap gap-1.5">
              {(
                [
                  ["ALL", `All (${doc.totalClauses})`],
                  ["ABUSIVE", `Red Flags (${doc.abusiveCount})`],
                  ["CAUTION", `Cautions (${doc.cautionCount})`],
                  ...(doc.omissionAudit
                    ? ([
                        ["MISSING", `Missing Protections (${missingCount})`],
                      ] as const)
                    : []),
                  ...(doc.deadlineRadar
                    ? ([
                        ["DEADLINES", `Deadlines (${deadlinesCount})`],
                      ] as const)
                    : []),
                  ["SAFE", `Safe (${safeCount})`],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setFilter(key)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                    filter === key
                      ? key === "MISSING"
                        ? "bg-indigo-700 text-white"
                        : key === "DEADLINES"
                          ? "bg-sky-700 text-white"
                          : "bg-slate-900 text-white"
                      : key === "MISSING"
                        ? "border border-indigo-200 bg-indigo-50 text-indigo-800 hover:bg-indigo-100"
                        : key === "DEADLINES"
                          ? "border border-sky-200 bg-sky-50 text-sky-800 hover:bg-sky-100"
                          : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Scrollable Clause Cards, Missing Protections, or Deadline Radar */}
          <div className="flex-1 space-y-3 overflow-y-auto p-4">
            {filter === "MISSING" && doc.omissionAudit ? (
              <MissingProtectionsPanel
                audit={doc.omissionAudit}
                language={doc.language}
              />
            ) : filter === "DEADLINES" && doc.deadlineRadar ? (
              <DeadlineRadarPanel
                radar={doc.deadlineRadar}
                documentTitle={doc.title}
                language={doc.language}
              />
            ) : (
              <>
                {filter === "ALL" &&
                  doc.deadlineRadar &&
                  deadlinesCount > 0 && (
                    <button
                      type="button"
                      onClick={() => setFilter("DEADLINES")}
                      className="flex w-full items-center justify-between gap-2 rounded-xl border border-sky-200 bg-sky-50/70 px-3.5 py-2.5 text-left text-xs transition hover:bg-sky-100/70"
                    >
                      <div className="flex items-start gap-2">
                        <CalendarClock className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" />
                        <div>
                          <p className="font-bold text-sky-950">
                            {doc.deadlineRadar.auto_renews
                              ? `Auto-renewal detected — ${deadlinesCount} calendar reminder${deadlinesCount === 1 ? "" : "s"} ready`
                              : `${deadlinesCount} critical contract deadline${deadlinesCount === 1 ? "" : "s"} detected`}
                          </p>
                          <p className="text-[11px] text-sky-800">
                            Open Deadline Radar to pick start date &amp; export
                            .ics reminders →
                          </p>
                        </div>
                      </div>
                      <span className="shrink-0 rounded-full bg-white px-2.5 py-0.5 text-[11px] font-bold text-sky-800 ring-1 ring-sky-200">
                        .ics
                      </span>
                    </button>
                  )}
                {filter === "ALL" &&
                  doc.omissionAudit &&
                  doc.omissionAudit.missing_count > 0 && (
                    <button
                      type="button"
                      onClick={() => setFilter("MISSING")}
                      className="flex w-full items-center justify-between gap-2 rounded-xl border border-indigo-200 bg-indigo-50/70 px-3.5 py-2.5 text-left text-xs transition hover:bg-indigo-100/70"
                    >
                      <div>
                        <p className="font-bold text-indigo-900">
                          {doc.omissionAudit.missing_count} key protection
                          {doc.omissionAudit.missing_count === 1 ? "" : "s"} not
                          found in this file
                        </p>
                        <p className="text-[11px] text-indigo-700">
                          Click to review omission checklist &amp; copy clauses
                          before signing →
                        </p>
                      </div>
                      <span className="shrink-0 rounded-full bg-white px-2.5 py-0.5 text-[11px] font-bold text-indigo-800 ring-1 ring-indigo-200">
                        {doc.omissionAudit.present_count}/
                        {doc.omissionAudit.total_checked}
                      </span>
                    </button>
                  )}

                {filteredClauses.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-xs text-slate-500">
                    No clauses match this filter.
                  </div>
                ) : (
                  filteredClauses.map((clause) => (
                    <ClauseCard
                      key={clause.id}
                      clause={clause}
                      isSelected={selectedClauseId === clause.id}
                      onSelect={() => setSelectedClauseId(clause.id)}
                      onInspectCitation={(cit) => setActiveCitation(cit)}
                    />
                  ))
                )}
              </>
            )}
          </div>

          {/* Floating Bottom Counter-Action CTA Bar */}
          <div className="flex flex-wrap gap-2 border-t border-slate-200 bg-white p-3.5">
            <button
              type="button"
              onClick={() => setActionDraftKind("NEGOTIATION_EMAIL")}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2.5 text-xs font-semibold text-white shadow-xs transition hover:bg-slate-800"
            >
              <Mail className="h-3.5 w-3.5" />
              Generate Negotiation Email
            </button>
            <button
              type="button"
              onClick={() => setActionDraftKind("ANPC_COMPLAINT")}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-xs font-semibold text-slate-800 transition hover:bg-slate-50"
            >
              <FileWarning className="h-3.5 w-3.5 text-amber-600" />
              Draft ANPC / Withdrawal
            </button>
          </div>
        </div>
      </div>

      <CitationModal
        citation={activeCitation}
        onClose={() => setActiveCitation(null)}
      />

      <ActionDraftModal
        documentId={doc.id}
        defaultLanguage={doc.language === "en" ? "en" : "ro"}
        initialDraftType={actionDraftKind}
        savedDrafts={savedDrafts}
        onDraftSaved={(draft) =>
          setSavedDrafts((prev) => [
            draft,
            ...prev.filter((item) => item.id !== draft.id),
          ])
        }
        onClose={() => setActionDraftKind(null)}
      />
    </div>
  );
}
