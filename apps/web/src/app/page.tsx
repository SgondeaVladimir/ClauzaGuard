import { headers } from "next/headers";
import { Lock, Scale, ShieldAlert } from "lucide-react";
import { HealthStatusCard } from "@/components/status/HealthStatusCard";
import { ContractUploadZone } from "@/components/upload/ContractUploadZone";
import { auth } from "@/lib/auth";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  let session = null;
  try {
    session = await auth.api.getSession({ headers: await headers() });
  } catch {
    session = null;
  }

  return (
    <div className="mx-auto max-w-5xl space-y-8">
      <section className="rounded-3xl border border-slate-200 bg-gradient-to-br from-slate-900 via-slate-900 to-slate-800 p-7 text-white shadow-sm sm:p-9">
        <span className="inline-flex items-center gap-2 rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-400/30">
          Romanian &amp; EU Consumer Contract Auditor
        </span>

        <h1 className="mt-4 max-w-2xl text-3xl font-bold tracking-tight sm:text-4xl">
          Spot abusive fine print before you sign.
        </h1>

        <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-base">
          Drop any apartment lease, gym membership, telecom agreement, or Terms
          of Service. ClauzaGuard masks your personal data locally, flags risky
          clauses directly on the PDF, cites exact Romanian &amp; EU statutes,
          and drafts negotiation emails or ANPC complaints in one click.
        </p>
      </section>

      <ContractUploadZone isAuthenticated={Boolean(session)} />

      <section className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
          <Lock className="h-5 w-5 text-emerald-600" />
          <h3 className="mt-3 text-sm font-semibold text-slate-900">
            Local PII Redaction
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            Romanian CNP, IBAN, phone numbers, emails, and ID series are masked
            locally before any external LLM synthesis call.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
          <Scale className="h-5 w-5 text-slate-800" />
          <h3 className="mt-3 text-sm font-semibold text-slate-900">
            Zero-Hallucination Law RAG
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            Hybrid pgvector + Romanian full-text search grounds every warning in
            real articles from Legea 193/2000, Codul Civil, OUG 34/2014 &amp;
            GDPR.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
          <ShieldAlert className="h-5 w-5 text-amber-600" />
          <h3 className="mt-3 text-sm font-semibold text-slate-900">
            One-Click Counter-Actions
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            Generate polite or firm negotiation emails, formal ANPC complaints,
            or 14-day withdrawal notices referencing every flagged clause.
          </p>
        </div>
      </section>

      <HealthStatusCard />
    </div>
  );
}
