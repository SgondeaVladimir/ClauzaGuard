"use client";

import Link from "next/link";
import { useState } from "react";
import {
  CheckCircle2,
  GitCompareArrows,
  Loader2,
  RotateCcw,
} from "lucide-react";

export interface ContradictionViewItem {
  id: string;
  isCrossDocument: boolean;
  sourcePolicyId: string;
  sourcePolicyTitle: string;
  targetPolicyId: string;
  targetPolicyTitle: string;
  sourceSection: string | null;
  sourceExcerpt: string;
  targetSection: string | null;
  targetExcerpt: string;
  nliScore: number;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  conflictSummary: string;
  recommendedFix: string;
  resolved: boolean;
}

interface ContradictionCompareCardProps {
  item: ContradictionViewItem;
  language?: string;
  onStatusChange?: (id: string, resolved: boolean) => void;
}

export function ContradictionCompareCard({
  item,
  language = "ro",
  onStatusChange,
}: ContradictionCompareCardProps) {
  const isRo = language === "ro";
  const [resolved, setResolved] = useState(item.resolved);
  const [saving, setSaving] = useState(false);

  async function handleToggleResolved() {
    setSaving(true);
    try {
      const next = !resolved;
      const res = await fetch(`/api/business/contradictions/${item.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ resolved: next }),
      });
      if (!res.ok) throw new Error("Failed to update contradiction status");
      setResolved(next);
      onStatusChange?.(item.id, next);
    } finally {
      setSaving(false);
    }
  }

  return (
    <article
      className={`rounded-2xl border p-4 shadow-2xs space-y-3 transition ${
        resolved
          ? "border-emerald-200 bg-emerald-50/30 opacity-80"
          : "border-red-200 bg-white"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
              resolved
                ? "bg-emerald-100 text-emerald-800"
                : item.severity === "CRITICAL" || item.severity === "HIGH"
                  ? "bg-red-100 text-red-800"
                  : "bg-amber-100 text-amber-900"
            }`}
          >
            <GitCompareArrows className="h-3 w-3" />
            {resolved ? (isRo ? "Rezolvat" : "Resolved") : item.severity}
          </span>

          <span className="rounded-md bg-slate-900 px-2 py-0.5 text-[10px] font-bold text-amber-300">
            {item.isCrossDocument
              ? isRo
                ? "Cross-Document"
                : "Cross-Document"
              : isRo
                ? "Intra-Document"
                : "Intra-Document"}
          </span>

          <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-700">
            NLI {Math.round(item.nliScore * 100)}%
          </span>
        </div>

        <button
          type="button"
          disabled={saving}
          onClick={() => void handleToggleResolved()}
          className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-bold transition disabled:opacity-50 ${
            resolved
              ? "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              : "bg-emerald-600 text-white hover:bg-emerald-700"
          }`}
        >
          {saving ? (
            <Loader2 className="h-3 w-3 animate-spin" />
          ) : resolved ? (
            <RotateCcw className="h-3 w-3" />
          ) : (
            <CheckCircle2 className="h-3 w-3" />
          )}
          {resolved
            ? isRo
              ? "Redeschide"
              : "Reopen"
            : isRo
              ? "Marchează Rezolvat"
              : "Mark Resolved"}
        </button>
      </div>

      {/* Conflict Summary */}
      <p className="text-xs font-bold leading-relaxed text-slate-900">
        {item.conflictSummary}
      </p>

      {/* Side-by-Side Excerpts */}
      <div className="grid gap-2.5 sm:grid-cols-2">
        <div className="rounded-xl border border-red-200 bg-red-50/40 p-3">
          <div className="flex items-center justify-between gap-1 text-[10px] font-bold uppercase tracking-wide text-red-800">
            <Link
              href={`/business/policies/${item.sourcePolicyId}`}
              className="truncate hover:underline"
            >
              Policy A: {item.sourcePolicyTitle}
            </Link>
          </div>
          {item.sourceSection && (
            <p className="mt-0.5 text-[10px] font-semibold text-slate-500">
              § {item.sourceSection}
            </p>
          )}
          <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
            &ldquo;{item.sourceExcerpt}&rdquo;
          </p>
        </div>

        <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-3">
          <div className="flex items-center justify-between gap-1 text-[10px] font-bold uppercase tracking-wide text-amber-900">
            <Link
              href={`/business/policies/${item.targetPolicyId}`}
              className="truncate hover:underline"
            >
              Policy B: {item.targetPolicyTitle}
            </Link>
          </div>
          {item.targetSection && (
            <p className="mt-0.5 text-[10px] font-semibold text-slate-500">
              § {item.targetSection}
            </p>
          )}
          <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
            &ldquo;{item.targetExcerpt}&rdquo;
          </p>
        </div>
      </div>

      {/* Reconciliation Recommendation */}
      <div className="rounded-xl border border-sky-200 bg-sky-50/60 px-3 py-2 text-xs text-sky-950">
        <strong className="font-bold">
          {isRo ? "Recomandare reconciliere:" : "Recommended fix:"}
        </strong>{" "}
        {item.recommendedFix}
      </div>
    </article>
  );
}
