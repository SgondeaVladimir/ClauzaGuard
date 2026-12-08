import Link from "next/link";
import { ArrowLeft, Lock, ShieldCheck, UploadCloud } from "lucide-react";
import {
  COMPLIANCE_FRAMEWORK_META,
  COMPLIANCE_FRAMEWORKS,
  POLICY_CATEGORIES,
  POLICY_CATEGORY_META,
} from "@clauzaguard/shared";

export default function BusinessUploadPlaceholderPage() {
  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
            Audit Corporate Policy or SOP
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Select document category and target compliance frameworks to run
            Stages B1–B6.
          </p>
        </div>
        <Link
          href="/business/dashboard"
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Library
        </Link>
      </div>

      {/* Corporate Secret Scrubber Privacy Badge */}
      <div className="flex items-center gap-2.5 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-xs font-medium text-sky-950">
        <Lock className="h-4 w-4 shrink-0 text-sky-700" />
        <span>
          <strong>Corporate Secret Scrubber Active:</strong> Internal RFC1918
          IPs, API keys, JWTs, Romanian CUI/CIF, and employee PII are redacted
          locally before any external LLM call.
        </span>
      </div>

      {/* Upload Dropzone & Preview Configuration */}
      <div className="rounded-2xl border border-slate-300/80 bg-white p-6 shadow-2xs space-y-6">
        <div className="rounded-2xl border-2 border-dashed border-slate-300 bg-slate-50/70 p-8 text-center">
          <UploadCloud className="mx-auto h-9 w-9 text-sky-700" />
          <p className="mt-2 text-sm font-bold text-slate-900">
            Policy PDF / DOCX Ingestion Pipeline activates in Phases B2–B6
          </p>
          <p className="mx-auto mt-1 max-w-lg text-xs text-slate-500">
            Phase B1 provisioned the dual-mode theme switcher, isolated database
            tables, and pgvector HNSW indexes. Next up: Phase B2 seeds the
            compliance control library (`NIS2_RO`, `ISO_27001_2022`, `GDPR_CORP`,
            `CODUL_MUNCII_RO`, `SOP_QUALITY`).
          </p>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <div>
            <h2 className="text-xs font-bold uppercase tracking-wide text-slate-500">
              Supported Document Categories
            </h2>
            <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
              {POLICY_CATEGORIES.map((cat) => (
                <div
                  key={cat}
                  className="rounded-xl border border-slate-200 bg-slate-50/60 p-3"
                >
                  <p className="text-xs font-bold text-slate-900">
                    {POLICY_CATEGORY_META[cat].label}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {POLICY_CATEGORY_META[cat].subtitle}
                  </p>
                </div>
              ))}
            </div>
          </div>

          <div>
            <h2 className="text-xs font-bold uppercase tracking-wide text-slate-500">
              Selectable Compliance Frameworks
            </h2>
            <div className="mt-2.5 space-y-2">
              {COMPLIANCE_FRAMEWORKS.map((fw) => (
                <div
                  key={fw}
                  className="flex items-start gap-2.5 rounded-xl border border-slate-200 bg-white p-3"
                >
                  <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" />
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-slate-900">
                        {COMPLIANCE_FRAMEWORK_META[fw].label}
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                        {COMPLIANCE_FRAMEWORK_META[fw].reference}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {COMPLIANCE_FRAMEWORK_META[fw].description}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
