import { headers } from "next/headers";
import { NextResponse } from "next/server";
import { auth } from "@/lib/auth";
import { prisma } from "@/lib/prisma";
import { readUploadedFile } from "@/lib/storage";

export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  context: { params: Promise<{ id: string }> },
) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id } = await context.params;
  const policy = await prisma.policyDocument.findFirst({
    where: { id, workspace: { ownerId: session.user.id } },
    select: { fileStorageKey: true, title: true },
  });

  if (!policy || !policy.fileStorageKey) {
    return NextResponse.json({ error: "Stored policy file not found" }, { status: 404 });
  }

  const file = await readUploadedFile(policy.fileStorageKey);
  if (!file) {
    return NextResponse.json({ error: "Stored policy file missing on disk" }, { status: 404 });
  }

  return new NextResponse(new Uint8Array(file.buffer), {
    status: 200,
    headers: {
      "Content-Type": file.contentType,
      "Content-Disposition": `inline; filename="policy-${id}${file.extension}"`,
      "Cache-Control": "private, max-age=300",
    },
  });
}
