"use client";

import { useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  ShieldAlert,
} from "lucide-react";
import {
  formatStatuteName,
  type LawCitationItem,
} from "@/components/audit/CitationModal";

export interface AuditClauseItem {
  id: string;
  clauseIndex: number;
  sectionHeading: string | null;
  originalText: string;
  pageNumber: number | null;
  boundingBoxJson: {
    x0: number;
    y0: number;
    x1: number;
    y1: number;
    pageWidth?: number;
    pageHeight?: number;
  } | null;
  severity: "SAFE" | "CAUTION" | "ABUSIVE";
  classifierConfidence: number;
  trapCategories: string[];
  plainExplanation: string | null;
  consumerImpact: string | null;
  suggestedRewrite: string | null;
  citedLawsJson: LawCitationItem[] | null;
}

interface ClauseCardProps {
  clause: AuditClauseItem;
  isSelected: boolean;
  onSelect: () => void;
  onInspectCitation: (citation: LawCitationItem) => void;
}

export function ClauseCard({
  clause,
  isSelected,
  onSelect,
  onInspectCitation,
}: ClauseCardProps) {
  const [expanded, setExpanded] = useState(
    clause.severity !== "SAFE" || isSelected,
  );
  const [copied, setCopied] = useState(false);

  const isExpanded = expanded || isSelected;
  const citations = Array.isArray(clause.citedLawsJson)
    ? clause.citedLawsJson
    : [];

  const styles = {
    ABUSIVE: {
      border: isSelected
        ? "border-red-500 ring-2 ring-red-200 bg-red-50/40"
        : "border-red-200 bg-white hover:border-red-300",
      badge: "bg-red-100 text-red-700",
      label: "Red Flag",
      icon: ShieldAlert,
    },
    CAUTION: {
      border: isSelected
        ? "border-amber-500 ring-2 ring-amber-200 bg-amber-50/40"
        : "border-amber-200 bg-white hover:border-amber-300",
      badge: "bg-amber-100 text-amber-800",
      label: "Caution",
      icon: AlertTriangle,
    },
    SAFE: {
      border: isSelected
        ? "border-emerald-500 ring-2 ring-emerald-200 bg-emerald-50/30"
        : "border-slate-200 bg-white hover:border-slate-300",
      badge: "bg-emerald-100 text-emerald-700",
      label: "Safe",
      icon: CheckCircle2,
    },
  }[clause.severity];

  const Icon = styles.icon;

  async function handleCopyRewrite(e: React.MouseEvent) {
    e.stopPropagation();
    if (!clause.suggestedRewrite) return;
    await navigator.clipboard.writeText(clause.suggestedRewrite);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  return (
    <article
      id={`clause-card-${clause.id}`}
      onClick={onSelect}
      className={`cursor-pointer rounded-xl border p-4 transition-all ${styles.border}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold ${styles.badge}`}
            >
              <Icon className="h-3 w-3" />
              {styles.label}
            </span>
            <span className="text-[11px] font-medium text-slate-400">
              {Math.round(clause.classifierConfidence * 100)}% conf.
            </span>
            {clause.pageNumber && (
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">
                Page {clause.pageNumber}
              </span>
            )}
          </div>

          <h4 className="mt-1.5 truncate text-sm font-semibold text-slate-900">
            {clause.sectionHeading || `Clause #${clause.clauseIndex + 1}`}
          </h4>
        </div>

        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            setExpanded((prev) => !prev);
          }}
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          aria-label="Toggle clause details"
        >
          {isExpanded ? (
            <ChevronUp className="h-4 w-4" />
          ) : (
            <ChevronDown className="h-4 w-4" />
          )}
        </button>
      </div>

      {clause.trapCategories.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {clause.trapCategories.map((cat) => (
            <span
              key={cat}
              className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600"
            >
              {cat.replaceAll("_", " ")}
            </span>
          ))}
        </div>
      )}

      {clause.plainExplanation && (
        <p className="mt-2.5 text-sm leading-relaxed text-slate-800">
          {clause.plainExplanation}
        </p>
      )}

      {isExpanded && (
        <div className="mt-3 space-y-3 border-t border-slate-100 pt-3">
          {clause.consumerImpact && (
            <div className="rounded-lg bg-slate-50 p-3">
              <p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
                Why It Matters
              </p>
              <p className="mt-1 text-xs leading-relaxed text-slate-700">
                {clause.consumerImpact}
              </p>
            </div>
          )}

          {citations.length > 0 && (
            <div>
              <p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
                Statutory Citations (click to read law)
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {citations.map((law, idx) => (
                  <button
                    key={`${law.statuteCode}-${law.articleNumber}-${idx}`}
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onInspectCitation(law);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-800 transition hover:bg-indigo-100"
                  >
                    <BookOpen className="h-3 w-3" />
                    {formatStatuteName(law.statuteCode).split("(")[0].trim()} —{" "}
                    {law.articleNumber}
                  </button>
                ))}
              </div>
            </div>
          )}

          {clause.suggestedRewrite && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-3">
              <div className="flex items-center justify-between gap-2">
                <p className="text-[11px] font-bold uppercase tracking-wide text-emerald-800">
                  Fair Replacement Wording
                </p>
                <button
                  type="button"
                  onClick={(e) => void handleCopyRewrite(e)}
                  className="inline-flex items-center gap-1 rounded-md bg-white px-2 py-1 text-[11px] font-semibold text-emerald-700 shadow-2xs ring-1 ring-emerald-200 transition hover:bg-emerald-50"
                >
                  {copied ? (
                    <>
                      <Check className="h-3 w-3" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3" />
                      Copy
                    </>
                  )}
                </button>
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
                {clause.suggestedRewrite}
              </p>
            </div>
          )}

          <div className="rounded-lg border border-slate-100 bg-slate-50/70 p-2.5">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
              Original Clause (PII Masked)
            </p>
            <p className="mt-1 text-xs italic leading-relaxed text-slate-600">
              &ldquo;{clause.originalText}&rdquo;
            </p>
          </div>
        </div>
      )}
    </article>
  );
}
