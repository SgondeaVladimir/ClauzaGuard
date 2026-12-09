"use client";

import { useMemo, useState } from "react";
import { diffWords } from "diff";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  ShieldAlert,
  UserCheck,
} from "lucide-react";

export interface PolicyFindingItem {
  id: string;
  statementIndex: number | null;
  sectionHeading: string | null;
  originalText: string | null;
  pageNumber: number | null;
  boundingBoxJson: {
    x0: number;
    y0: number;
    x1: number;
    y1: number;
    pageWidth?: number;
    pageHeight?: number;
  } | null;
  findingType: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  confidence: number;
  issueTitle: string;
  explanation: string;
  auditImpact: string;
  suggestedRewrite: string | null;
  suggestedOwner: string | null;
  remediationEffort: string | null;
  citedControlCode: string | null;
}

interface RedlineDiffCardProps {
  finding: PolicyFindingItem;
  isSelected: boolean;
  onSelect: () => void;
  language?: string;
}

const SEVERITY_STYLE: Record<
  PolicyFindingItem["severity"],
  { badge: string; border: string }
> = {
  CRITICAL: {
    badge: "bg-red-100 text-red-800 ring-red-200",
    border: "border-red-300",
  },
  HIGH: {
    badge: "bg-orange-100 text-orange-800 ring-orange-200",
    border: "border-orange-300",
  },
  MEDIUM: {
    badge: "bg-amber-100 text-amber-900 ring-amber-200",
    border: "border-amber-200",
  },
  LOW: {
    badge: "bg-sky-100 text-sky-900 ring-sky-200",
    border: "border-sky-200",
  },
};

export function RedlineDiffCard({
  finding,
  isSelected,
  onSelect,
  language = "ro",
}: RedlineDiffCardProps) {
  const [expanded, setExpanded] = useState(
    finding.severity === "CRITICAL" || finding.severity === "HIGH",
  );
  const [copied, setCopied] = useState(false);
  const isRo = language === "ro";
  const sev = SEVERITY_STYLE[finding.severity] ?? SEVERITY_STYLE.MEDIUM;

  const wordDiff = useMemo(() => {
    if (!finding.originalText || !finding.suggestedRewrite) return null;
    return diffWords(finding.originalText, finding.suggestedRewrite);
  }, [finding.originalText, finding.suggestedRewrite]);

  async function handleCopyRewrite(e: React.MouseEvent) {
    e.stopPropagation();
    if (!finding.suggestedRewrite) return;
    await navigator.clipboard.writeText(finding.suggestedRewrite);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  return (
    <article
      id={`policy-finding-${finding.id}`}
      onClick={onSelect}
      className={`cursor-pointer rounded-xl border bg-white p-3.5 shadow-2xs transition ${
        isSelected
          ? `${sev.border} ring-2 ring-sky-600/30`
          : "border-slate-200 hover:border-slate-300"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ring-1 ${sev.badge}`}
          >
            <ShieldAlert className="h-3 w-3" />
            {finding.severity}
          </span>
          <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-700">
            {finding.findingType.replaceAll("_", " ")}
          </span>
          {finding.remediationEffort && (
            <span className="rounded-md bg-sky-50 px-1.5 py-0.5 text-[10px] font-semibold text-sky-800">
              {finding.remediationEffort.replaceAll("_", " ")}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          {finding.pageNumber && <span>p. {finding.pageNumber}</span>}
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setExpanded((prev) => !prev);
            }}
            className="rounded p-0.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
            aria-label="Toggle redline details"
          >
            {expanded ? (
              <ChevronUp className="h-4 w-4" />
            ) : (
              <ChevronDown className="h-4 w-4" />
            )}
          </button>
        </div>
      </div>

      <h4 className="mt-2 text-xs font-bold text-slate-900">
        {finding.issueTitle}
      </h4>

      {finding.sectionHeading && (
        <p className="mt-0.5 text-[10px] font-semibold text-sky-800">
          § {finding.sectionHeading}
        </p>
      )}

      <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
        {finding.explanation}
      </p>

      <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px]">
        {finding.suggestedOwner && (
          <span className="inline-flex items-center gap-1 rounded-md bg-indigo-50 px-2 py-0.5 font-semibold text-indigo-800">
            <UserCheck className="h-3 w-3" />
            {finding.suggestedOwner}
          </span>
        )}
        {finding.citedControlCode && (
          <span className="rounded-md bg-slate-900 px-2 py-0.5 font-mono font-semibold text-sky-300">
            {finding.citedControlCode}
          </span>
        )}
      </div>

      {expanded && (
        <div className="mt-3 space-y-2.5 border-t border-slate-100 pt-2.5">
          <p className="text-[11px] text-slate-500">
            <strong className="text-slate-700">
              {isRo ? "Impact la audit:" : "Audit impact:"}
            </strong>{" "}
            {finding.auditImpact}
          </p>

          {/* Word-Level Visual Redline Diff */}
          {finding.suggestedRewrite && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] font-bold uppercase tracking-wide text-emerald-900">
                  {wordDiff
                    ? isRo
                      ? "Redline Diff (Original vs. Audit-Ready)"
                      : "Visual Redline Diff (Original vs. Audit-Ready)"
                    : isRo
                      ? "Recomandare Audit-Ready"
                      : "Audit-Ready Rewrite"}
                </span>
                <button
                  type="button"
                  onClick={(e) => void handleCopyRewrite(e)}
                  className="inline-flex items-center gap-1 rounded-md bg-white px-2 py-0.5 text-[11px] font-semibold text-emerald-800 ring-1 ring-emerald-200 transition hover:bg-emerald-50"
                >
                  {copied ? (
                    <>
                      <Check className="h-3 w-3" />
                      {isRo ? "Copiat" : "Copied"}
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3" />
                      {isRo ? "Copiază Rewrite" : "Copy Rewrite"}
                    </>
                  )}
                </button>
              </div>

              {wordDiff ? (
                <p className="rounded-lg bg-white p-2.5 text-xs leading-relaxed text-slate-800 ring-1 ring-slate-200/80">
                  {wordDiff.map((part, idx) =>
                    part.removed ? (
                      <del
                        key={idx}
                        className="rounded bg-red-100 px-0.5 text-red-800 line-through"
                      >
                        {part.value}
                      </del>
                    ) : part.added ? (
                      <ins
                        key={idx}
                        className="rounded bg-emerald-100 px-0.5 font-semibold text-emerald-900 no-underline"
                      >
                        {part.value}
                      </ins>
                    ) : (
                      <span key={idx}>{part.value}</span>
                    ),
                  )}
                </p>
              ) : (
                <p className="rounded-lg bg-white p-2.5 text-xs leading-relaxed text-slate-800 ring-1 ring-emerald-100">
                  {finding.suggestedRewrite}
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </article>
  );
}
