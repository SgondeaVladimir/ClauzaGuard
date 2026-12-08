import type { ComplianceFramework } from "@clauzaguard/database";
import { prisma } from "@/lib/prisma";

const DEFAULT_FRAMEWORKS: ComplianceFramework[] = ["NIS2_RO", "ISO_27001_2022"];

export async function getOrCreateDefaultWorkspace(userId: string) {
  let workspaces = await prisma.corporateWorkspace.findMany({
    where: { ownerId: userId },
    orderBy: { createdAt: "asc" },
    include: {
      _count: {
        select: {
          policies: true,
          contradictions: { where: { resolved: false } },
        },
      },
    },
  });

  if (workspaces.length === 0) {
    const created = await prisma.corporateWorkspace.create({
      data: {
        ownerId: userId,
        name: "Default Company Workspace",
        industry: "Technology & Operations",
        defaultFrameworks: DEFAULT_FRAMEWORKS,
      },
      include: {
        _count: {
          select: {
            policies: true,
            contradictions: { where: { resolved: false } },
          },
        },
      },
    });
    workspaces = [created];
  }

  return {
    workspaces,
    activeWorkspace: workspaces[0],
  };
}

export async function getAuthorizedWorkspace(
  userId: string,
  requestedWorkspaceId?: string | null,
) {
  const { workspaces, activeWorkspace } =
    await getOrCreateDefaultWorkspace(userId);

  if (!requestedWorkspaceId) {
    return { workspaces, activeWorkspace };
  }

  const matched = workspaces.find((ws) => ws.id === requestedWorkspaceId);
  return {
    workspaces,
    activeWorkspace: matched ?? activeWorkspace,
  };
}
