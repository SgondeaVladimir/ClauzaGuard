import { headers } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import type { ComplianceFramework } from "@clauzaguard/shared";
import { PolicyUploadForm } from "@/components/business/PolicyUploadForm";
import { auth } from "@/lib/auth";
import { getOrCreateDefaultWorkspace } from "@/lib/business-workspace";

export const dynamic = "force-dynamic";

export default async function BusinessUploadPage() {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    redirect("/auth/login?next=/business/upload");
  }

  const { activeWorkspace } = await getOrCreateDefaultWorkspace(
    session.user.id,
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
            Audit Corporate Policy or SOP
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Upload a PDF or DOCX to run governance hygiene checks, compliance
            control gap mapping, redline rewrites, and NLI contradiction
            detection.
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

      <PolicyUploadForm
        workspaceId={activeWorkspace.id}
        workspaceName={activeWorkspace.name}
        defaultFrameworks={
          activeWorkspace.defaultFrameworks as ComplianceFramework[]
        }
      />
    </div>
  );
}
