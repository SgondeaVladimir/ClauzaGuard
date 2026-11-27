import { prisma } from "@/lib/prisma";
import { shredUploadedFile } from "@/lib/storage";

const DEFAULT_RETENTION_DAYS = 30;
const THROTTLE_INTERVAL_MS = 6 * 60 * 60 * 1000; // Run lazy check at most every 6h

let lastSweepAt = 0;

/**
 * GDPR / Section 10 Data Retention:
 * Automatically shreds uploaded contract files older than `retentionDays` (default 30 days)
 * and clears `fileStorageKey` while keeping anonymized audit metadata unless deleted.
 */
export async function purgeExpiredContractFiles(
  retentionDays: number = DEFAULT_RETENTION_DAYS,
): Promise<{ checked: number; shredded: number }> {
  const cutoff = new Date(Date.now() - retentionDays * 24 * 60 * 60 * 1000);

  const expired = await prisma.document.findMany({
    where: {
      fileStorageKey: { not: null },
      createdAt: { lt: cutoff },
    },
    select: { id: true, fileStorageKey: true },
    take: 100,
  });

  let shredded = 0;
  for (const doc of expired) {
    await shredUploadedFile(doc.fileStorageKey);
    await prisma.document.update({
      where: { id: doc.id },
      data: { fileStorageKey: null },
    });
    shredded += 1;
  }

  return { checked: expired.length, shredded };
}

export function triggerLazyRetentionSweep(): void {
  const now = Date.now();
  if (now - lastSweepAt < THROTTLE_INTERVAL_MS) {
    return;
  }
  lastSweepAt = now;
  void purgeExpiredContractFiles(DEFAULT_RETENTION_DAYS).catch(() => {
    // Non-blocking background cleanup
  });
}
