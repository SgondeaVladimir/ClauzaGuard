import { headers } from "next/headers";
import { redirect } from "next/navigation";
import type { ComplianceFramework } from "@clauzaguard/shared";
import {
  BusinessShell,
  type BusinessWorkspaceItem,
} from "@/components/business/BusinessShell";
import { auth } from "@/lib/auth";
import { getOrCreateDefaultWorkspace } from "@/lib/business-workspace";

export const dynamic = "force-dynamic";

export default async function BusinessLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    redirect("/auth/login?next=/business/dashboard");
  }

  const { workspaces, activeWorkspace } = await getOrCreateDefaultWorkspace(
    session.user.id,
  );

  const serialized: BusinessWorkspaceItem[] = workspaces.map((ws) => ({
    id: ws.id,
    name: ws.name,
    industry: ws.industry,
    defaultFrameworks: ws.defaultFrameworks as ComplianceFramework[],
    policyCount: ws._count.policies,
    openContradictionCount: ws._count.contradictions,
  }));

  const serializedActive =
    serialized.find((w) => w.id === activeWorkspace.id) ?? serialized[0];

  return (
    <BusinessShell workspaces={serialized} activeWorkspace={serializedActive}>
      {children}
    </BusinessShell>
  );
}
