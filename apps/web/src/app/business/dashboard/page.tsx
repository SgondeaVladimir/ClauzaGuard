import { headers } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  GitCompareArrows,
  ShieldAlert,
  UploadCloud,
} from "lucide-react";
import {
  COMPLIANCE_FRAMEWORK_META,
  COMPLIANCE_FRAMEWORKS,
  getReadinessBand,
  POLICY_CATEGORY_META,
  type ComplianceFramework,
  type PolicyCategory,
} from "@clauzaguard/shared";
import { auth } from "@/lib/auth";
import { getOrCreateDefaultWorkspace } from "@/lib/business-workspace";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export default async function BusinessDashboardPage() {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    redirect("/auth/login?next=/business/dashboard");
  }

  const { activeWorkspace } = await getOrCreateDefaultWorkspace(
    session.user.id,
  );

  const [policies, openCriticalGaps, openContradictions] = await Promise.all([
    prisma.policyDocument.findMany({
      where: { workspaceId: activeWorkspace.id },
      orderBy: { createdAt: "desc" },
      select: {
        id: true,
        title: true,
        category: true,
        versionNumber: true,
        language: true,
        targetFrameworks: true,
        status: true,
        readinessScore: true,
        metadataJson: true,
        createdAt: true,
      },
    }),
    prisma.controlAssessment.count({
      where: {
        policy: { workspaceId: activeWorkspace.id },
        status: { in: ["MISSING", "CONFLICTING"] },
      },
    }),
    prisma.policyContradiction.count({
      where: {
        workspaceId: activeWorkspace.id,
        resolved: false,
      },
    }),
  ]);

  const scoredPolicies = policies.filter(
    (p) => typeof p.readinessScore === "number",
  );
  const avgReadiness =
    scoredPolicies.length > 0
      ? Math.round(
          scoredPolicies.reduce((sum, p) => sum + (p.readinessScore ?? 0), 0) /
            scoredPolicies.length,
        )
      : null;

  const avgBand =
    avgReadiness !== null ? getReadinessBand(avgReadiness) : null;

  return (
    <div className="space-y-6">
      {/* Page Title */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-sky-100 px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-sky-900">
            GRC &amp; Operational Quality Workspace
          </span>
          <h1 className="mt-1.5 text-2xl font-extrabold tracking-tight text-slate-900">
            Corporate Policy Library
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Audit internal IT policies, HR{" "}
            <span className="italic">Regulament Intern</span>, GDPR standards,
            and SOPs for compliance gaps, vague obligations, and cross-document
            contradictions.
          </p>
        </div>

        <Link
          href="/business/upload"
          className="inline-flex items-center gap-2 rounded-xl bg-sky-700 px-4 py-2.5 text-sm font-bold text-white shadow-xs transition hover:bg-sky-800"
        >
          <UploadCloud className="h-4 w-4" />
          + Audit Policy / SOP
        </Link>
      </div>

      {/* Top Enterprise KPI Strip (Section 7.1) */}
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-2xl border border-slate-300/80 bg-white p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs font-bold uppercase tracking-wide text-slate-500">
            <span>Avg. Readiness Score</span>
            <CheckCircle2 className="h-4 w-4 text-sky-600" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900">
              {avgReadiness !== null ? avgReadiness : "—"}
            </span>
            <span className="text-xs font-semibold text-slate-400">/ 100</span>
            {avgBand && (
              <span
                className={`ml-auto rounded-full px-2 py-0.5 text-[10px] font-bold ${
                  avgBand === "AUDIT_READY"
                    ? "bg-emerald-100 text-emerald-800"
                    : avgBand === "MODERATE_GAPS"
                      ? "bg-amber-100 text-amber-800"
                      : "bg-red-100 text-red-800"
                }`}
              >
                {avgBand === "AUDIT_READY"
                  ? "Audit Ready"
                  : avgBand === "MODERATE_GAPS"
                    ? "Moderate Gaps"
                    : "Critical Gaps"}
              </span>
            )}
          </div>
          <p className="mt-1.5 text-[11px] text-slate-500">
            Higher is better (100 = Audit-Ready)
          </p>
        </div>

        <div className="rounded-2xl border border-slate-300/80 bg-white p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs font-bold uppercase tracking-wide text-slate-500">
            <span>Active Policies</span>
            <FileText className="h-4 w-4 text-slate-600" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900">
              {policies.length}
            </span>
            <span className="text-xs font-medium text-slate-500">
              {policies.length === 1 ? "document" : "documents"}
            </span>
          </div>
          <p className="mt-1.5 text-[11px] text-slate-500">
            Stored in {activeWorkspace.name}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-300/80 bg-white p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs font-bold uppercase tracking-wide text-slate-500">
            <span>Open Critical Gaps</span>
            <ShieldAlert className="h-4 w-4 text-amber-600" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900">
              {openCriticalGaps}
            </span>
            <span className="text-xs font-medium text-slate-500">
              controls missing/conflicting
            </span>
          </div>
          <p className="mt-1.5 text-[11px] text-slate-500">
            Across selected compliance packs
          </p>
        </div>

        <div className="rounded-2xl border border-slate-300/80 bg-white p-4 shadow-2xs">
          <div className="flex items-center justify-between text-xs font-bold uppercase tracking-wide text-slate-500">
            <span>Policy Contradictions</span>
            <GitCompareArrows className="h-4 w-4 text-red-600" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900">
              {openContradictions}
            </span>
            <span className="text-xs font-medium text-slate-500">
              unresolved conflicts
            </span>
          </div>
          <Link
            href="/business/contradictions"
            className="mt-1.5 inline-block text-[11px] font-semibold text-sky-700 hover:underline"
          >
            Open Contradictions Center →
          </Link>
        </div>
      </section>

      {/* Policy Library Table or Clean Onboarding Empty State */}
      <section className="overflow-hidden rounded-2xl border border-slate-300/80 bg-white shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50/70 px-5 py-3.5">
          <div>
            <h2 className="text-sm font-bold text-slate-900">
              Audited Corporate Policies &amp; SOPs
            </h2>
            <p className="text-xs text-slate-500">
              Versioned corporate documents with compliance coverage and
              readiness tracking.
            </p>
          </div>
          <span className="rounded-full bg-sky-100 px-2.5 py-0.5 text-[11px] font-bold text-sky-900">
            {policies.length} {policies.length === 1 ? "Policy" : "Policies"}
          </span>
        </div>

        {policies.length === 0 ? (
          <div className="p-8 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-900 text-sky-400 shadow-xs">
              <FileText className="h-6 w-6" />
            </div>
            <h3 className="mt-4 text-base font-bold text-slate-900">
              Audit your first corporate policy or SOP
            </h3>
            <p className="mx-auto mt-1.5 max-w-xl text-xs leading-relaxed text-slate-600">
              Your workspace{" "}
              <strong className="text-slate-900">{activeWorkspace.name}</strong>{" "}
              is ready for full 6-stage GRC audits: secret scrubbing, governance
              hygiene, compliance control mapping, redline rewrites, NLI
              cross-document contradictions, and Excel matrix exports.
            </p>

            {/* Supported Compliance Packs Preview */}
            <div className="mx-auto mt-6 grid max-w-4xl gap-2.5 text-left sm:grid-cols-2 lg:grid-cols-5">
              {COMPLIANCE_FRAMEWORKS.map((fw) => {
                const meta = COMPLIANCE_FRAMEWORK_META[fw];
                return (
                  <div
                    key={fw}
                    className="rounded-xl border border-slate-200 bg-slate-50/70 p-3"
                  >
                    <p className="text-xs font-bold text-slate-900">
                      {meta.shortLabel}
                    </p>
                    <p className="mt-0.5 text-[10px] font-semibold text-sky-700">
                      {meta.reference}
                    </p>
                    <p className="mt-1 text-[10px] leading-snug text-slate-500">
                      {meta.description}
                    </p>
                  </div>
                );
              })}
            </div>

            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <Link
                href="/business/upload"
                className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-bold text-white transition hover:bg-sky-700"
              >
                <UploadCloud className="h-4 w-4 text-amber-400" />
                Upload Policy / SOP for Audit
              </Link>
              <Link
                href="/dashboard"
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
              >
                Switch back to Personal Contracts
              </Link>
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3">Policy / SOP</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Ver.</th>
                  <th className="px-4 py-3">Frameworks</th>
                  <th className="px-4 py-3">Readiness Score</th>
                  <th className="px-4 py-3">Review Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {policies.map((pol) => {
                  const metaObj = pol.metadataJson as {
                    is_stale?: boolean;
                  } | null;
                  const isStale = Boolean(metaObj?.is_stale);
                  const score = pol.readinessScore ?? 0;
                  const band = getReadinessBand(score);
                  return (
                    <tr key={pol.id} className="hover:bg-slate-50/80">
                      <td className="px-5 py-3.5">
                        <Link
                          href={`/business/policies/${pol.id}`}
                          className="font-bold text-slate-900 hover:text-sky-700 hover:underline"
                        >
                          {pol.title}
                        </Link>
                      </td>
                      <td className="px-4 py-3.5 text-slate-600">
                        {POLICY_CATEGORY_META[pol.category as PolicyCategory]
                          ?.label ?? pol.category}
                      </td>
                      <td className="px-4 py-3.5">
                        <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold text-amber-300">
                          v{pol.versionNumber}
                        </span>
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="flex flex-wrap gap-1">
                          {(pol.targetFrameworks as ComplianceFramework[]).map(
                            (fw) => (
                              <span
                                key={fw}
                                className="rounded bg-sky-50 px-1.5 py-0.5 text-[10px] font-bold text-sky-900 ring-1 ring-sky-200"
                              >
                                {COMPLIANCE_FRAMEWORK_META[fw]?.shortLabel ?? fw}
                              </span>
                            ),
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3.5">
                        {pol.readinessScore !== null ? (
                          <div className="flex items-center gap-2">
                            <div className="h-2 w-20 overflow-hidden rounded-full bg-slate-200">
                              <div
                                className={`h-full rounded-full ${
                                  band === "AUDIT_READY"
                                    ? "bg-emerald-600"
                                    : band === "MODERATE_GAPS"
                                      ? "bg-amber-500"
                                      : "bg-red-600"
                                }`}
                                style={{ width: `${score}%` }}
                              />
                            </div>
                            <span className="font-extrabold text-slate-900">
                              {score}
                            </span>
                          </div>
                        ) : (
                          <span className="text-slate-500">{pol.status}</span>
                        )}
                      </td>
                      <td className="px-4 py-3.5">
                        {isStale ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                            <AlertTriangle className="h-3 w-3" />
                            Overdue
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                            Current
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3.5 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            href={`/business/policies/${pol.id}`}
                            className="rounded-lg bg-slate-900 px-2.5 py-1 text-[11px] font-bold text-white transition hover:bg-sky-700"
                          >
                            Inspect
                          </Link>
                          <a
                            href={`/api/business/policies/${pol.id}/export?format=xlsx`}
                            className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            .xlsx
                          </a>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
