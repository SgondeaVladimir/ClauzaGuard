import path from "node:path";
import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/lib/auth";
import {
  analyzePolicyFileWithMl,
  diffPolicyVersionsWithMl,
} from "@/lib/business-ml-client";
import { persistBusinessAuditResult } from "@/lib/business-policy-persist";
import { prisma } from "@/lib/prisma";
import { saveUploadedFile } from "@/lib/storage";

export const dynamic = "force-dynamic";

const MAX_FILE_BYTES = 15 * 1024 * 1024;
const ALLOWED_EXTS = new Set([".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"]);

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const { id: parentId } = await context.params;
  const parent = await prisma.policyDocument.findFirst({
    where: { id: parentId, workspace: { ownerId: session.user.id } },
    include: {
      childVersions: {
        select: { versionNumber: true },
        orderBy: { versionNumber: "desc" },
        take: 1,
      },
    },
  });

  if (!parent) {
    return NextResponse.json(
      { error: "Parent policy not found" },
      { status: 404 },
    );
  }

  let createdPolicyId: string | null = null;

  try {
    const formData = await request.formData();
    const uploaded = formData.get("file");
    if (!(uploaded instanceof File) || uploaded.size === 0) {
      return NextResponse.json(
        { error: "Please upload a non-empty revised PDF or DOCX file." },
        { status: 400 },
      );
    }
    if (uploaded.size > MAX_FILE_BYTES) {
      return NextResponse.json(
        { error: "File exceeds 15 MB limit." },
        { status: 413 },
      );
    }
    const ext = path.extname(uploaded.name).toLowerCase();
    if (!ALLOWED_EXTS.has(ext)) {
      return NextResponse.json(
        { error: `Unsupported file type '${ext}'.` },
        { status: 400 },
      );
    }

    const nextVersion =
      Math.max(
        parent.versionNumber,
        parent.childVersions[0]?.versionNumber ?? parent.versionNumber,
      ) + 1;

    const newPolicy = await prisma.policyDocument.create({
      data: {
        workspaceId: parent.workspaceId,
        parentPolicyId: parent.id,
        versionNumber: nextVersion,
        title: parent.title,
        category: parent.category,
        language: parent.language,
        targetFrameworks: parent.targetFrameworks,
        status: "PARSING_OCR",
      },
    });
    createdPolicyId = newPolicy.id;

    const buffer = Buffer.from(await uploaded.arrayBuffer());
    const storageKey = await saveUploadedFile(
      session.user.id,
      newPolicy.id,
      uploaded.name,
      buffer,
    );
    await prisma.policyDocument.update({
      where: { id: newPolicy.id },
      data: { fileStorageKey: storageKey, status: "CLASSIFYING" },
    });

    const mlResult = await analyzePolicyFileWithMl({
      buffer,
      filename: uploaded.name,
      mimeType: uploaded.type || "application/pdf",
      workspaceId: parent.workspaceId,
      policyId: newPolicy.id,
      category: parent.category,
      targetFrameworks: parent.targetFrameworks,
      languageHint: parent.language === "en" ? "en" : "ro",
      checkCrossDocContradictions: true,
    });

    const updated = await persistBusinessAuditResult(newPolicy.id, mlResult);

    const diff = await diffPolicyVersionsWithMl({
      oldPolicyId: parent.id,
      newPolicyId: newPolicy.id,
    });

    return NextResponse.json(
      {
        id: updated.id,
        policy: updated,
        diff,
      },
      { status: 201 },
    );
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to upload revised version.";
    if (createdPolicyId) {
      await prisma.policyDocument
        .update({
          where: { id: createdPolicyId },
          data: { status: "FAILED", errorMessage: message.slice(0, 500) },
        })
        .catch(() => {});
    }
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
