import path from "node:path";
import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/lib/auth";
import { analyzePolicyFileWithMl } from "@/lib/business-ml-client";
import {
  parseComplianceFrameworks,
  parsePolicyCategory,
  persistBusinessAuditResult,
} from "@/lib/business-policy-persist";
import { getAuthorizedWorkspace } from "@/lib/business-workspace";
import { prisma } from "@/lib/prisma";
import { saveUploadedFile } from "@/lib/storage";

export const dynamic = "force-dynamic";

const MAX_FILE_BYTES = 15 * 1024 * 1024; // 15 MB
const ALLOWED_EXTS = new Set([".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"]);

export async function POST(request: NextRequest) {
  const session = await auth.api.getSession({ headers: await headers() });
  if (!session) {
    return NextResponse.json(
      { error: "Please sign in to audit corporate policies." },
      { status: 401 },
    );
  }

  let createdPolicyId: string | null = null;

  try {
    const formData = await request.formData();
    const uploaded = formData.get("file");
    if (!(uploaded instanceof File)) {
      return NextResponse.json(
        { error: "Missing policy PDF or DOCX file upload." },
        { status: 400 },
      );
    }

    if (uploaded.size === 0) {
      return NextResponse.json(
        { error: "Uploaded file is empty." },
        { status: 400 },
      );
    }
    if (uploaded.size > MAX_FILE_BYTES) {
      return NextResponse.json(
        { error: "File exceeds the 15 MB maximum upload limit." },
        { status: 413 },
      );
    }

    const ext = path.extname(uploaded.name).toLowerCase();
    if (!ALLOWED_EXTS.has(ext)) {
      return NextResponse.json(
        {
          error: `Unsupported file type '${ext}'. Accepted: .pdf, .docx, .png, .jpg`,
        },
        { status: 400 },
      );
    }

    const requestedWorkspaceId = String(formData.get("workspaceId") ?? "").trim() || null;
    const { activeWorkspace } = await getAuthorizedWorkspace(
      session.user.id,
      requestedWorkspaceId,
    );

    const category = parsePolicyCategory(String(formData.get("category") ?? ""));
    const targetFrameworks = parseComplianceFrameworks(
      formData.get("targetFrameworks"),
    );
    const languageHint = String(formData.get("languageHint") ?? "auto");
    const checkCrossDoc =
      String(formData.get("checkCrossDocContradictions") ?? "true") !== "false";
    const titleInput = String(formData.get("title") ?? "").trim();
    const title = titleInput || uploaded.name.replace(/\.[^.]+$/, "");

    const policy = await prisma.policyDocument.create({
      data: {
        workspaceId: activeWorkspace.id,
        title,
        category,
        language: languageHint === "en" ? "en" : "ro",
        targetFrameworks,
        status: "PARSING_OCR",
      },
    });
    createdPolicyId = policy.id;

    const buffer = Buffer.from(await uploaded.arrayBuffer());
    const storageKey = await saveUploadedFile(
      session.user.id,
      policy.id,
      uploaded.name,
      buffer,
    );

    await prisma.policyDocument.update({
      where: { id: policy.id },
      data: { fileStorageKey: storageKey, status: "CLASSIFYING" },
    });

    const mlResult = await analyzePolicyFileWithMl({
      buffer,
      filename: uploaded.name,
      mimeType: uploaded.type || "application/pdf",
      workspaceId: activeWorkspace.id,
      policyId: policy.id,
      category,
      targetFrameworks,
      languageHint,
      checkCrossDocContradictions: checkCrossDoc,
    });

    const updated = await persistBusinessAuditResult(policy.id, mlResult);

    return NextResponse.json(
      {
        id: updated.id,
        policy: updated,
        metrics: mlResult.metrics,
      },
      { status: 201 },
    );
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Failed to audit corporate policy.";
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
