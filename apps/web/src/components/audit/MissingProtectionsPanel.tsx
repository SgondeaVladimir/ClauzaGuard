"use client";

import { useState } from "react";
import {
  BookOpen,
  Check,
  CheckCircle2,
  Copy,
  FileSearch,
  Info,
  ShieldQuestion,
} from "lucide-react";
import type { OmissionAudit, ProtectionCheckItem } from "@clauzaguard/shared";
import { formatStatuteName } from "@/components/audit/CitationModal";

interface MissingProtectionsPanelProps {
  audit: OmissionAudit;
  language: string;
}

export function MissingProtectionsPanel({
  audit,
  language,
}: MissingProtectionsPanelProps) {
  const [copiedCode, setCopiedCode] = useState<string | null>(null);
  const [showPresent, setShowPresent] = useState(false);

  const isRo = language === "ro";
  const coveragePct =
    audit.total_checked > 0
      ? Math.round((audit.present_count / audit.total_checked) * 100)
      : 100;

  async function handleCopySuggested(item: ProtectionCheckItem) {
    await navigator.clipboard.writeText(item.suggested_clause);
    setCopiedCode(item.code);
    setTimeout(() => setCopiedCode(null), 1800);
  }

  return (
    <div className="space-y-3">
      {/* Coverage Overview Card */}
      <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FileSearch className="h-4 w-4 text-indigo-700" />
            <h3 className="text-xs font-bold uppercase tracking-wide text-indigo-900">
              {isRo ? "Audit Omisiuni (Protecții Lipsă)" : "Omission Audit (Missing Protections)"}
            </h3>
          </div>
          <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-bold text-indigo-800 ring-1 ring-indigo-200">
            {audit.present_count}/{audit.total_checked}{" "}
            {isRo ? "găsite" : "found"}
          </span>
        </div>

        <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-indigo-100">
          <div
            className="h-full rounded-full bg-indigo-600 transition-all duration-500"
            style={{ width: `${coveragePct}%` }}
          />
        </div>

        <p className="mt-2 text-[11px] leading-relaxed text-indigo-900/80">
          {isRo
            ? "Verificăm protecțiile esențiale așteptate pentru acest tip de contract. Elementele de mai jos nu au fost găsite în text — verifică-le înainte de semnare."
            : "Checks key consumer protections expected for this contract type. Items below were not found in this file — verify before signing."}
        </p>
      </div>

      {/* Explicit Short-Excerpt Guardrail Banner */}
      {audit.is_short_excerpt && audit.short_excerpt_note && (
        <div className="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-[11px] leading-relaxed text-slate-600">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" />
          <span>{audit.short_excerpt_note}</span>
        </div>
      )}

      {/* Missing Protection Cards */}
      {audit.missing_protections.length === 0 ? (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs font-medium text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>
            {isRo
              ? "Toate protecțiile cheie verificate pentru acest tip de contract apar în document."
              : "All key protections checked for this contract type were found in this file."}
          </span>
        </div>
      ) : (
        <div className="space-y-2.5">
          {audit.missing_protections.map((item) => (
            <article
              key={item.code}
              className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-2xs transition hover:border-indigo-300"
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-bold text-indigo-800 ring-1 ring-indigo-200">
                  <ShieldQuestion className="h-3 w-3" />
                  {item.framing_note}
                </span>

                <span
                  className={`rounded-md px-2 py-0.5 text-[10px] font-bold uppercase ${
                    item.importance === "CRITICAL"
                      ? "bg-amber-100 text-amber-800"
                      : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {item.importance === "CRITICAL"
                    ? isRo
                      ? "Esențial"
                      : "Key Protection"
                    : isRo
                      ? "Recomandat"
                      : "Recommended"}
                </span>
              </div>

              <h4 className="mt-2 text-sm font-bold text-slate-900">
                {item.title}
              </h4>

              <p className="mt-1 text-xs leading-relaxed text-slate-600">
                {item.why_it_matters}
              </p>

              <div className="mt-2 inline-flex items-center gap-1.5 rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                <BookOpen className="h-3 w-3 text-indigo-600" />
                {formatStatuteName(item.legal_basis.statute_code).split("(")[0].trim()}{" "}
                — {item.legal_basis.article_number}
              </div>

              <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50/50 p-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-bold uppercase tracking-wide text-emerald-800">
                    {isRo
                      ? "Clauză recomandată de adăugat"
                      : "Suggested Clause to Request"}
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleCopySuggested(item)}
                    className="inline-flex items-center gap-1 rounded-md bg-white px-2 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200 transition hover:bg-emerald-50"
                  >
                    {copiedCode === item.code ? (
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
                <p className="mt-1 text-xs leading-relaxed text-slate-800">
                  {item.suggested_clause}
                </p>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Collapsible Found Protections */}
      {audit.present_protections.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white">
          <button
            type="button"
            onClick={() => setShowPresent((prev) => !prev)}
            className="flex w-full items-center justify-between px-3.5 py-2.5 text-xs font-semibold text-emerald-800 hover:bg-slate-50"
          >
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
              {isRo
                ? `Protecții găsite în document (${audit.present_protections.length})`
                : `Protections found in file (${audit.present_protections.length})`}
            </span>
            <span className="text-[11px] text-slate-400">
              {showPresent ? (isRo ? "Ascunde" : "Hide") : isRo ? "Afișează" : "Show"}
            </span>
          </button>

          {showPresent && (
            <ul className="space-y-1.5 border-t border-slate-100 px-3.5 py-2.5">
              {audit.present_protections.map((item) => (
                <li
                  key={item.code}
                  className="flex items-center justify-between gap-2 text-xs text-slate-700"
                >
                  <span className="inline-flex items-center gap-1.5">
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                    {item.title}
                  </span>
                  <span className="text-[10px] font-medium text-slate-400">
                    {item.legal_basis.article_number}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
