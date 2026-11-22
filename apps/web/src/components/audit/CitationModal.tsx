"use client";

import { BookOpen, X } from "lucide-react";

export interface LawCitationItem {
  statuteCode: string;
  articleNumber: string;
  snippet: string;
  relevanceScore?: number;
}

interface CitationModalProps {
  citation: LawCitationItem | null;
  onClose: () => void;
}

const STATUTE_LABELS: Record<string, string> = {
  LEGEA_193_2000: "Legea nr. 193/2000 (Clauze Abuzive)",
  EU_DIR_93_13: "Directiva UE 93/13/CEE (Unfair Contract Terms)",
  OUG_34_2014: "OUG nr. 34/2014 (Drepturile Consumatorilor)",
  COD_CIVIL: "Codul Civil al României (Locațiune & Închiriere)",
  OUG_140_2021: "OUG nr. 140/2021 (Garanția Legală de 2 Ani)",
  LEGEA_363_2007: "Legea nr. 363/2007 (Practici Comerciale Incorecte)",
  EU_GDPR: "Regulamentul (UE) 2016/679 (GDPR)",
};

export function formatStatuteName(code: string): string {
  return STATUTE_LABELS[code] ?? code.replaceAll("_", " ");
}

export function CitationModal({ citation, onClose }: CitationModalProps) {
  if (!citation) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-xs"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
    >
      <div
        className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200">
              <BookOpen className="h-4 w-4" />
            </span>
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-indigo-700">
                {formatStatuteName(citation.statuteCode)}
              </p>
              <h3 className="text-base font-bold text-slate-900">
                {citation.articleNumber}
              </h3>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
            aria-label="Close legal citation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm leading-relaxed text-slate-700">
          {citation.snippet}
        </div>

        <div className="mt-4 flex items-center justify-between text-xs text-slate-400">
          <span>Verified against ClauzaGuard Statutory RAG Corpus</span>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
