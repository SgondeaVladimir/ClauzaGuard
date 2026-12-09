"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  GitBranch,
  Loader2,
  PlusCircle,
  TrendingDown,
  TrendingUp,
  UploadCloud,
} from "lucide-react";
import type { BusinessVersionDiffResponse } from "@/lib/business-ml-client";

interface VersionLink {
  id: string;
  title: string;
  versionNumber: number;
  readinessScore: number | null;
}

interface VersionDiffPanelProps {
  policyId: string;
  versionNumber: number;
  parentPolicy: VersionLink | null;
  childVersions: VersionLink[];
  language?: string;
}

export function VersionDiffPanel({
  policyId,
  versionNumber,
  parentPolicy,
  childVersions,
  language = "ro",
}: VersionDiffPanelProps) {
  const router = useRouter();
  const isRo = language === "ro";
  const [diff, setDiff] = useState<BusinessVersionDiffResponse | null>(null);
  const [loadingDiff, setLoadingDiff] = useState(Boolean(parentPolicy));
  const [diffError, setDiffError] = useState<string | null>(null);

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  useEffect(() => {
    if (!parentPolicy) {
      setLoadingDiff(false);
      return;
    }
    let active = true;
    setLoadingDiff(true);
    setDiffError(null);
    fetch(`/api/business/policies/${policyId}/diff`)
      .then(async (res) => {
        const data = (await res.json()) as {
          diff?: BusinessVersionDiffResponse;
          error?: string;
        };
        if (!res.ok || !data.diff) {
          throw new Error(data.error || "Could not load version diff.");
        }
        if (active) setDiff(data.diff);
      })
      .catch((err) => {
        if (active) {
          setDiffError(
            err instanceof Error ? err.message : "Failed to compute diff.",
          );
        }
      })
      .finally(() => {
        if (active) setLoadingDiff(false);
      });
    return () => {
      active = false;
    };
  }, [policyId, parentPolicy]);

  async function handleUploadRevisedVersion(
    e: React.ChangeEvent<HTMLInputElement>,
  ) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadError(null);
    setUploading(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await fetch(
        `/api/business/policies/${policyId}/upload-version`,
        {
          method: "POST",
          body: formData,
        },
      );
      const data = (await res.json()) as { id?: string; error?: string };
      if (!res.ok || !data.id) {
        throw new Error(data.error || "Failed to upload revised version.");
      }
      router.push(`/business/policies/${data.id}?tab=diff`);
      router.refresh();
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : "Upload revised version failed.",
      );
      setUploading(false);
    }
  }

  return (
    <div className="space-y-4">
      {/* Upload Next Version Card */}
      <div className="rounded-2xl border border-sky-200 bg-sky-50/70 p-4 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <GitBranch className="h-4 w-4 text-sky-700" />
            <h3 className="text-xs font-bold uppercase tracking-wide text-sky-950">
              {isRo
                ? `Încarcă Versiunea Revizuită (v${versionNumber + 1})`
                : `Upload Revised Policy Version (v${versionNumber + 1})`}
            </h3>
          </div>
          <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-bold text-sky-800 ring-1 ring-sky-200">
            Current: v{versionNumber}
          </span>
        </div>

        <p className="text-xs text-sky-900/80">
          {isRo
            ? "Încarcă versiunea actualizată (PDF/DOCX) pentru a rula Semantic Policy Diff (BAAI/bge-m3) și a măsura saltul scorului Audit Readiness."
            : "Upload a revised PDF/DOCX to run Semantic Policy Diff (BAAI/bge-m3) and measure Readiness Score improvement."}
        </p>

        <label
          className={`inline-flex cursor-pointer items-center gap-2 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-bold text-white transition hover:bg-sky-700 ${
            uploading ? "pointer-events-none opacity-60" : ""
          }`}
        >
          {uploading ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              {isRo
                ? "Se analizează și se compară v" + (versionNumber + 1) + "..."
                : `Auditing & diffing v${versionNumber + 1}...`}
            </>
          ) : (
            <>
              <UploadCloud className="h-3.5 w-3.5 text-amber-400" />
              {isRo
                ? `Selectează PDF/DOCX pentru v${versionNumber + 1}`
                : `Select PDF/DOCX for v${versionNumber + 1}`}
            </>
          )}
          <input
            type="file"
            accept=".pdf,.docx"
            disabled={uploading}
            onChange={(e) => void handleUploadRevisedVersion(e)}
            className="hidden"
          />
        </label>

        {uploadError && (
          <p className="rounded-lg bg-red-50 px-2.5 py-1.5 text-xs font-medium text-red-700">
            {uploadError}
          </p>
        )}

        {/* Quick links to newer/older versions */}
        {(parentPolicy || childVersions.length > 0) && (
          <div className="flex flex-wrap gap-1.5 pt-1 text-[11px]">
            {parentPolicy && (
              <Link
                href={`/business/policies/${parentPolicy.id}`}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-50"
              >
                ← v{parentPolicy.versionNumber} ({parentPolicy.readinessScore ?? "—"}/100)
              </Link>
            )}
            {childVersions.map((child) => (
              <Link
                key={child.id}
                href={`/business/policies/${child.id}?tab=diff`}
                className="rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 font-bold text-emerald-800 hover:bg-emerald-100"
              >
                v{child.versionNumber} ({child.readinessScore ?? "—"}/100) →
              </Link>
            ))}
          </div>
        )}
      </div>

      {/* Semantic Version Diff Body (when parentPolicy exists) */}
      {!parentPolicy ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-5 text-center text-xs text-slate-500">
          {isRo
            ? "Aceasta este versiunea inițială (v1). Încarcă v2 mai sus pentru a vizualiza comparația Before/After."
            : "This is the initial version (v1). Upload v2 above to view Before/After Readiness Score deltas and resolved issues."}
        </div>
      ) : loadingDiff ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white p-6 text-xs text-slate-500">
          <Loader2 className="h-4 w-4 animate-spin text-sky-600" />
          Computing BAAI/bge-m3 semantic diff against v
          {parentPolicy.versionNumber}...
        </div>
      ) : diffError ? (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-700">
          {diffError}
        </div>
      ) : diff ? (
        <div className="space-y-3">
          {/* Before -> After Score Delta Hero */}
          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-lg font-extrabold text-slate-900">
                <span className="text-slate-500">
                  v{diff.old_version}: {diff.score_delta.old_overall}
                </span>
                <ArrowRight className="h-4 w-4 text-slate-400" />
                <span>
                  v{diff.new_version}: {diff.score_delta.new_overall}
                </span>
              </div>

              <span
                className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-extrabold ${
                  diff.score_delta.overall_delta >= 0
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-red-100 text-red-800"
                }`}
              >
                {diff.score_delta.overall_delta >= 0 ? (
                  <TrendingUp className="h-3.5 w-3.5" />
                ) : (
                  <TrendingDown className="h-3.5 w-3.5" />
                )}
                {diff.score_delta.overall_delta >= 0 ? "+" : ""}
                {diff.score_delta.overall_delta} pts
              </span>
            </div>

            <p className="text-xs text-slate-600">{diff.summary}</p>

            {/* Sub-score deltas */}
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {[
                ["Compliance", diff.score_delta.compliance_delta],
                ["Clarity", diff.score_delta.clarity_delta],
                ["Consistency", diff.score_delta.consistency_delta],
                ["Governance", diff.score_delta.governance_delta],
              ].map(([label, delta]) => {
                const n = Number(delta);
                return (
                  <div
                    key={String(label)}
                    className="rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-2 text-center"
                  >
                    <p className="text-[10px] font-bold uppercase text-slate-500">
                      {label}
                    </p>
                    <p
                      className={`mt-0.5 text-sm font-extrabold ${
                        n > 0
                          ? "text-emerald-700"
                          : n < 0
                            ? "text-red-700"
                            : "text-slate-700"
                      }`}
                    >
                      {n > 0 ? `+${n}` : n}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Control Status Improvements */}
          {diff.control_transitions.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 space-y-2">
              <h4 className="text-xs font-bold uppercase tracking-wide text-slate-700">
                Control Coverage Transitions ({diff.control_transitions.length})
              </h4>
              <ul className="space-y-1.5 text-xs">
                {diff.control_transitions.map((t) => (
                  <li
                    key={t.control_code}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 px-2.5 py-1.5"
                  >
                    <span className="font-mono text-[11px] font-bold text-slate-800">
                      {t.control_code}
                    </span>
                    <span
                      className={`font-bold ${
                        t.direction === "IMPROVED"
                          ? "text-emerald-700"
                          : "text-red-700"
                      }`}
                    >
                      {t.old_status} → {t.new_status}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Resolved vs Newly Introduced Findings */}
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3 space-y-1.5">
              <h4 className="flex items-center gap-1.5 text-xs font-bold text-emerald-900">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                Resolved ({diff.resolved_findings.length})
              </h4>
              {diff.resolved_findings.length === 0 ? (
                <p className="text-[11px] text-slate-500">None yet.</p>
              ) : (
                <ul className="space-y-1 text-[11px] text-emerald-950">
                  {diff.resolved_findings.map((f, idx) => (
                    <li key={idx}>• {f.issue_title}</li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-3 space-y-1.5">
              <h4 className="flex items-center gap-1.5 text-xs font-bold text-amber-900">
                <PlusCircle className="h-3.5 w-3.5 text-amber-600" />
                Newly Introduced ({diff.new_findings.length})
              </h4>
              {diff.new_findings.length === 0 ? (
                <p className="text-[11px] text-emerald-700 font-medium">
                  Zero new defects introduced!
                </p>
              ) : (
                <ul className="space-y-1 text-[11px] text-amber-950">
                  {diff.new_findings.map((f, idx) => (
                    <li key={idx}>• {f.issue_title}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Semantic Clause Changes */}
          {diff.clause_changes.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 space-y-2">
              <h4 className="text-xs font-bold uppercase tracking-wide text-slate-700">
                Semantic Clause Changes ({diff.clause_changes.length})
              </h4>
              <div className="space-y-2">
                {diff.clause_changes.slice(0, 12).map((ch, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-[11px] space-y-1"
                  >
                    <div className="flex items-center justify-between">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                          ch.change_type === "ADDED"
                            ? "bg-emerald-100 text-emerald-800"
                            : ch.change_type === "REMOVED"
                              ? "bg-red-100 text-red-800"
                              : "bg-sky-100 text-sky-800"
                        }`}
                      >
                        {ch.change_type}
                      </span>
                      {typeof ch.similarity_score === "number" && (
                        <span className="text-[10px] text-slate-400">
                          sim {Math.round(ch.similarity_score * 100)}%
                        </span>
                      )}
                    </div>
                    {ch.old_text && (
                      <p className="text-red-800 line-through">{ch.old_text}</p>
                    )}
                    {ch.new_text && (
                      <p className="font-medium text-emerald-900">
                        {ch.new_text}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}
