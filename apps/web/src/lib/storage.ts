import crypto from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";

const UPLOADS_ROOT = path.resolve(process.cwd(), "../../.clauzaguard_uploads");
const SAFE_SEGMENT_RE = /^[a-zA-Z0-9_-]+$/;

const EXT_TO_MIME: Record<string, string> = {
  ".pdf": "application/pdf",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".docx":
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
};

function resolveSafePath(storageKey: string): string {
  const normalized = path.normalize(storageKey).replace(/^(\.\.(\/|\\|$))+/, "");
  const fullPath = path.resolve(UPLOADS_ROOT, normalized);
  if (!fullPath.startsWith(UPLOADS_ROOT)) {
    throw new Error("Invalid file storage key.");
  }
  return fullPath;
}

export async function saveUploadedFile(
  userId: string,
  documentId: string,
  originalFilename: string,
  buffer: Buffer,
): Promise<string> {
  if (!SAFE_SEGMENT_RE.test(userId) || !SAFE_SEGMENT_RE.test(documentId)) {
    throw new Error("Unsafe storage identifier.");
  }
  const ext = path.extname(originalFilename).toLowerCase() || ".pdf";
  if (!(ext in EXT_TO_MIME)) {
    throw new Error(`Unsupported file extension: ${ext}`);
  }

  const userDir = path.join(UPLOADS_ROOT, userId);
  await fs.mkdir(userDir, { recursive: true });

  const storageKey = `${userId}/${documentId}${ext}`;
  const fullPath = resolveSafePath(storageKey);
  await fs.writeFile(fullPath, buffer);
  return storageKey;
}

export async function readUploadedFile(storageKey: string): Promise<{
  buffer: Buffer;
  contentType: string;
  extension: string;
} | null> {
  try {
    const fullPath = resolveSafePath(storageKey);
    const buffer = await fs.readFile(fullPath);
    const extension = path.extname(fullPath).toLowerCase();
    return {
      buffer,
      contentType: EXT_TO_MIME[extension] ?? "application/octet-stream",
      extension,
    };
  } catch {
    return null;
  }
}

export async function shredUploadedFile(
  storageKey: string | null | undefined,
): Promise<void> {
  if (!storageKey) return;
  try {
    const fullPath = resolveSafePath(storageKey);
    const stat = await fs.stat(fullPath);
    if (stat.isFile() && stat.size > 0) {
      // Overwrite with random bytes before unlinking (GDPR shred)
      await fs.writeFile(fullPath, crypto.randomBytes(Math.min(stat.size, 1024 * 1024)));
    }
    await fs.unlink(fullPath);
  } catch {
    // Already deleted or missing
  }
}
