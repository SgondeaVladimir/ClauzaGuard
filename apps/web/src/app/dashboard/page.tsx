import { headers } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import {
  Activity,
  FileText,
  Lock,
  Plus,
  Shield,
  ShieldAlert,
} from "lucide-react";
import {
  DashboardDocumentsTable,
  type DashboardDocSummary,
} from "@/components/dashboard/DashboardDocumentsTable";
import { HealthStatusCard } from "@/components/status/HealthStatusCard";
import { auth } from "@/lib/auth";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export default async function DashboardPage() {
  const session = await auth.api.getSession({
    headers: await headers(),
  });

  if (!session) {
    redirect("/auth/login?next=/dashboard");
  }

  const rawDocuments = await prisma.document.findMany({
    where: { userId: session.user.id },
    orderBy: { createdAt: "desc" },
    select: {
      id: true,
      title: true,
      contractType: true,
      language: true,
      status: true,
      riskScore: true,
      totalClauses: true,
      abusiveCount: true,
      cautionCount: true,
      piiRedactedCount: true,
      omissionAuditJson: true,
      createdAt: true,
    },
  });

  const documents: DashboardDocSummary[] = rawDocuments.map((d) => {
    const omission = d.omissionAuditJson as { missing_count?: number } | null;
    return {
      id: d.id,
      title: d.title,
      contractType: d.contractType,
      language: d.language,
      status: d.status,
      riskScore: d.riskScore,
      totalClauses: d.totalClauses,
      abusiveCount: d.abusiveCount,
      cautionCount: d.cautionCount,
      piiRedactedCount: d.piiRedactedCount,
      missingProtectionsCount: omission?.missing_count ?? 0,
      createdAt: d.createdAt.toISOString(),
    };
  });

  const totalTraps = documents.reduce(
    (sum, doc) => sum + doc.abusiveCount + doc.cautionCount,
    0,
  );
  const totalPiiRedacted = documents.reduce(
    (sum, doc) => sum + doc.piiRedactedCount,
    0,
  );
  const scored = documents.filter((d) => typeof d.riskScore === "number");
  const avgRiskScore =
    scored.length > 0
      ? Math.round(
        scored.reduce((sum, d) => sum + (d.riskScore ?? 0), 0) /
        scored.length,
      )
      : 0;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {/* Header Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-2xs">
        <div className="flex items-center gap-3.5">
          <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200">
            <Shield className="h-6 w-6" />
          </span>
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
              Contract Audit Workspace
            </p>
            <h1 className="text-xl font-bold text-slate-900">
              Welcome back, {session.user.name || session.user.email}
            </h1>
            <p className="text-xs text-slate-500">{session.user.email}</p>
          </div>
        </div>

        <Link
          href="/"
          className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white shadow-xs transition hover:bg-slate-800"
        >
          <Plus className="h-4 w-4 text-emerald-400" />
          Upload &amp; Audit Contract
        </Link>
      </div>

      {/* Analytics Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <FileText className="h-4 w-4 text-slate-600" />
            Scanned Contracts
          </div>
          <p className="mt-2.5 text-3xl font-extrabold text-slate-900">
            {documents.length}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <ShieldAlert className="h-4 w-4 text-red-600" />
            Traps Caught
          </div>
          <p className="mt-2.5 text-3xl font-extrabold text-red-700">
            {totalTraps}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <Lock className="h-4 w-4 text-emerald-600" />
            PII Tokens Masked
          </div>
          <p className="mt-2.5 text-3xl font-extrabold text-emerald-700">
            {totalPiiRedacted}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <Activity className="h-4 w-4 text-amber-600" />
            Avg. Risk Score
          </div>
          <p className="mt-2.5 text-3xl font-extrabold text-slate-900">
            {avgRiskScore}
            <span className="text-base font-medium text-slate-400"> / 100</span>
          </p>
        </div>
      </div>

      {/* Past Audits Table */}
      <DashboardDocumentsTable initialDocuments={documents} />

      {/* Live Infrastructure Health */}
      <HealthStatusCard />
    </div>
  );
}
