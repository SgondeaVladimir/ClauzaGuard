import { headers } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import type { ContradictionViewItem } from "@/components/business/ContradictionCompareCard";
import { WorkspaceContradictionsList } from "@/components/business/WorkspaceContradictionsList";
import { auth } from "@/lib/auth";
import { getOrCreateDefaultWorkspace } from "@/lib/business-workspace";
import { prisma } from "@/lib/prisma";

export const dynamic = "force-dynamic";

export default async function BusinessContradictionsPage() {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    redirect("/auth/login?next=/business/contradictions");
  }

  const { activeWorkspace } = await getOrCreateDefaultWorkspace(
    session.user.id,
  );

  const rows = await prisma.policyContradiction.findMany({
    where: { workspaceId: activeWorkspace.id },
    orderBy: [{ resolved: "asc" }, { nliScore: "desc" }],
    include: {
      sourcePolicy: { select: { id: true, title: true } },
      targetPolicy: { select: { id: true, title: true } },
    },
  });

  const serialized: ContradictionViewItem[] = rows.map((r) => ({
    id: r.id,
    isCrossDocument: r.isCrossDocument,
    sourcePolicyId: r.sourcePolicyId,
    sourcePolicyTitle: r.sourcePolicy.title,
    targetPolicyId: r.targetPolicyId,
    targetPolicyTitle: r.targetPolicy.title,
    sourceSection: r.sourceSection,
    sourceExcerpt: r.sourceExcerpt,
    targetSection: r.targetSection,
    targetExcerpt: r.targetExcerpt,
    nliScore: r.nliScore,
    severity: r.severity,
    conflictSummary: r.conflictSummary,
    recommendedFix: r.recommendedFix,
    resolved: r.resolved,
  }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
            Workspace Contradictions Center
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Intra-document and cross-document policy conflicts detected across{" "}
            <strong className="text-slate-900">{activeWorkspace.name}</strong>.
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

      <WorkspaceContradictionsList items={serialized} />
    </div>
  );
}
