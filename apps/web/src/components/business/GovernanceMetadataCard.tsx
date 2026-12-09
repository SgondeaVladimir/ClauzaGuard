"use client";

import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  FileWarning,
  ShieldCheck,
} from "lucide-react";
import type { BusinessGovernanceMetadata } from "@/lib/business-ml-client";

interface GovernanceMetadataCardProps {
  metadata: BusinessGovernanceMetadata | null;
  language?: string;
}

export function GovernanceMetadataCard({
  metadata,
  language = "ro",
}: GovernanceMetadataCardProps) {
  const isRo = language === "ro";

  if (!metadata) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
        {isRo
          ? "Metadatele de guvernanță nu au fost încă extrase."
          : "Governance metadata has not been extracted yet."}
      </div>
    );
  }

  const fields = [
    { label: isRo ? "Cod Document" : "Document ID", value: metadata.document_id },
    { label: isRo ? "Versiune" : "Version", value: metadata.version },
    { label: isRo ? "Proprietar Rol" : "Owner Role", value: metadata.owner },
    { label: isRo ? "Aprobator" : "Approver", value: metadata.approver },
    {
      label: isRo ? "Intrare în vigoare" : "Effective Date",
      value: metadata.effective_date,
    },
    {
      label: isRo ? "Ultima revizuire" : "Last Reviewed",
      value: metadata.last_reviewed_date,
    },
    {
      label: isRo ? "Următoarea revizuire" : "Next Review",
      value: metadata.next_review_date,
    },
    {
      label: isRo ? "Clasificare" : "Classification",
      value: metadata.classification,
    },
  ];

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-sky-700" />
          <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
            {isRo
              ? "Igienă Antet & Guvernanță Document"
              : "Document Control & Governance Hygiene"}
          </h3>
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
            metadata.is_stale
              ? "bg-amber-100 text-amber-800"
              : "bg-emerald-100 text-emerald-800"
          }`}
        >
          {metadata.is_stale
            ? isRo
              ? "Revizuire Expirată / Lipsă"
              : "Stale / Review Missing"
            : isRo
              ? "Ciclu Activ"
              : "Current"}
        </span>
      </div>

      {/* Staleness Warning */}
      {metadata.is_stale && metadata.stale_reason && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <CalendarClock className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <span>{metadata.stale_reason}</span>
        </div>
      )}

      {/* Key-Value Metadata Grid */}
      <div className="grid grid-cols-2 gap-2">
        {fields.map((f) => (
          <div
            key={f.label}
            className={`rounded-xl border px-3 py-2 text-xs ${
              f.value
                ? "border-slate-200 bg-slate-50/70"
                : "border-dashed border-amber-300 bg-amber-50/40"
            }`}
          >
            <p className="text-[10px] font-bold uppercase tracking-wide text-slate-400">
              {f.label}
            </p>
            <p
              className={`mt-0.5 truncate font-semibold ${
                f.value ? "text-slate-900" : "text-amber-700"
              }`}
            >
              {f.value || (isRo ? "Lipsă în antet" : "Missing")}
            </p>
          </div>
        ))}
      </div>

      {/* Repealed / Outdated Statutory & Standard References */}
      {metadata.outdated_references && metadata.outdated_references.length > 0 ? (
        <div className="rounded-xl border border-red-200 bg-red-50/70 p-3 space-y-1.5">
          <div className="flex items-center gap-1.5 text-xs font-bold text-red-800">
            <FileWarning className="h-4 w-4 shrink-0" />
            {isRo
              ? `Referințe legislative / standarde abrogate (${metadata.outdated_references.length})`
              : `Repealed Laws & Retired Standards (${metadata.outdated_references.length})`}
          </div>
          <ul className="space-y-1 text-[11px] text-red-900">
            {metadata.outdated_references.map((ref) => (
              <li key={ref.code} className="flex items-start gap-1.5">
                <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-red-600" />
                <span>
                  <strong>{ref.matched_text}</strong> →{" "}
                  <span className="font-semibold text-emerald-900">
                    {ref.replacement}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-emerald-700">
          <CheckCircle2 className="h-3.5 w-3.5" />
          {isRo
            ? "Nicio lege sau ediție de standard abrogată detectată (ex. ISO 27001:2013, Legea 362/2018)."
            : "No repealed laws or retired standards detected (e.g., ISO 27001:2013, Law 362/2018)."}
        </div>
      )}
    </div>
  );
}
