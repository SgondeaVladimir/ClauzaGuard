import { headers } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, GitCompareArrows } from "lucide-react";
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

  const contradictions = await prisma.policyContradiction.findMany({
    where: { workspaceId: activeWorkspace.id },
    orderBy: { createdAt: "desc" },
    include: {
      sourcePolicy: { select: { id: true, title: true } },
      targetPolicy: { select: { id: true, title: true } },
    },
  });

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

      {contradictions.length === 0 ? (
        <div className="rounded-2xl border border-slate-300/80 bg-white p-10 text-center shadow-2xs">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-900 text-amber-400">
            <GitCompareArrows className="h-6 w-6" />
          </div>
          <h2 className="mt-4 text-base font-bold text-slate-900">
            No policy contradictions recorded yet
          </h2>
          <p className="mx-auto mt-1.5 max-w-lg text-xs leading-relaxed text-slate-600">
            Once corporate policies are audited in this workspace (Phase B5 NLI
            Contradiction Engine), conflicting rules such as mismatched backup
            restore frequencies or password expiry cycles will appear here
            side-by-side.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {contradictions.map((c) => (
            <article
              key={c.id}
              className="rounded-2xl border border-slate-300 bg-white p-4 shadow-2xs"
            >
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-bold text-slate-900">
                  {c.sourcePolicy.title} vs. {c.targetPolicy.title}
                </span>
                <span className="rounded-full bg-red-100 px-2 py-0.5 text-[10px] font-bold text-red-700">
                  {c.severity} • NLI {Math.round(c.nliScore * 100)}%
                </span>
              </div>
              <p className="mt-2 text-xs text-slate-700">{c.conflictSummary}</p>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
