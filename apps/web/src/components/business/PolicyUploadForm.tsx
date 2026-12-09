"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  CheckSquare,
  FileText,
  GitCompareArrows,
  Loader2,
  Lock,
  Square,
  UploadCloud,
} from "lucide-react";
import {
  COMPLIANCE_FRAMEWORK_META,
  COMPLIANCE_FRAMEWORKS,
  POLICY_CATEGORIES,
  POLICY_CATEGORY_META,
  type ComplianceFramework,
  type PolicyCategory,
} from "@clauzaguard/shared";

interface PolicyUploadFormProps {
  workspaceId: string;
  workspaceName: string;
  defaultFrameworks: ComplianceFramework[];
}

const CATEGORY_PRESET_FRAMEWORKS: Record<PolicyCategory, ComplianceFramework[]> = {
  IT_SECURITY_POLICY: ["NIS2_RO", "ISO_27001_2022"],
  HR_INTERNAL_REGULATION: ["CODUL_MUNCII_RO", "GDPR_CORP"],
  PRIVACY_GDPR_POLICY: ["GDPR_CORP", "ISO_27001_2022"],
  PROCEDURE_SOP: ["SOP_QUALITY", "ISO_27001_2022"],
  INCIDENT_RUNBOOK: ["NIS2_RO", "SOP_QUALITY"],
  VENDOR_SUPPLY_CHAIN_POLICY: ["NIS2_RO", "ISO_27001_2022", "GDPR_CORP"],
  GENERAL_GOVERNANCE: ["ISO_27001_2022", "SOP_QUALITY"],
};

export function PolicyUploadForm({
  workspaceId,
  workspaceName,
  defaultFrameworks,
}: PolicyUploadFormProps) {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<PolicyCategory>("IT_SECURITY_POLICY");
  const [selectedFrameworks, setSelectedFrameworks] = useState<
    ComplianceFramework[]
  >(defaultFrameworks.length > 0 ? defaultFrameworks : ["NIS2_RO", "ISO_27001_2022"]);
  const [languageHint, setLanguageHint] = useState<"auto" | "ro" | "en">("auto");
  const [checkCrossDoc, setCheckCrossDoc] = useState(true);
  const [dragging, setDragging] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [stageMessage, setStageMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function handleCategorySelect(nextCat: PolicyCategory) {
    setCategory(nextCat);
    setSelectedFrameworks(CATEGORY_PRESET_FRAMEWORKS[nextCat]);
  }

  function toggleFramework(fw: ComplianceFramework) {
    setSelectedFrameworks((prev) =>
      prev.includes(fw)
        ? prev.length > 1
          ? prev.filter((item) => item !== fw)
          : prev
        : [...prev, fw],
    );
  }

  function handlePickedFile(picked: File | null) {
    setError(null);
    if (!picked) return;
    if (picked.size > 15 * 1024 * 1024) {
      setError("File exceeds the 15 MB upload limit.");
      return;
    }
    setFile(picked);
    if (!title.trim()) {
      setTitle(picked.name.replace(/\.[^.]+$/, ""));
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      setError("Please select or drag-and-drop a PDF or DOCX corporate policy.");
      return;
    }

    setError(null);
    setSubmitting(true);
    setStageMessage(
      "Running Stages B1–B6: OCR → Secret Scrubber → Compliance Gap RAG → NLI Contradictions...",
    );

    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("workspaceId", workspaceId);
      formData.append("title", title.trim() || file.name.replace(/\.[^.]+$/, ""));
      formData.append("category", category);
      formData.append("targetFrameworks", JSON.stringify(selectedFrameworks));
      formData.append("languageHint", languageHint);
      formData.append("checkCrossDocContradictions", String(checkCrossDoc));

      const res = await fetch("/api/business/policies/upload", {
        method: "POST",
        body: formData,
      });

      const data = (await res.json()) as { id?: string; error?: string };
      if (!res.ok || !data.id) {
        throw new Error(data.error || "Policy audit failed.");
      }

      router.push(`/business/policies/${data.id}`);
      router.refresh();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to run policy audit.",
      );
      setSubmitting(false);
      setStageMessage(null);
    }
  }

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="space-y-6">
      {/* Live Privacy Badge */}
      <div className="flex items-center gap-2.5 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-xs font-medium text-sky-950">
        <Lock className="h-4 w-4 shrink-0 text-sky-700" />
        <span>
          <strong>Corporate Secret Scrubber Active:</strong> Internal IPs
          (RFC1918), API keys, JWTs, CUI/CIF, and employee PII are redacted
          locally in <strong>{workspaceName}</strong> before any external LLM
          call.
        </span>
      </div>

      {/* Drag-and-Drop File Upload Zone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const dropped = e.dataTransfer.files?.[0] ?? null;
          handlePickedFile(dropped);
        }}
        className={`rounded-2xl border-2 border-dashed p-8 text-center transition ${
          dragging
            ? "border-sky-600 bg-sky-50"
            : file
              ? "border-emerald-400 bg-emerald-50/40"
              : "border-slate-300 bg-white hover:border-sky-400"
        }`}
      >
        {file ? (
          <div className="space-y-2">
            <FileText className="mx-auto h-10 w-10 text-emerald-600" />
            <p className="text-sm font-bold text-slate-900">{file.name}</p>
            <p className="text-xs text-slate-500">
              {(file.size / 1024).toFixed(1)} KB • Ready for 6-stage GRC audit
            </p>
            <label className="inline-block cursor-pointer text-xs font-semibold text-sky-700 hover:underline">
              Choose a different file
              <input
                type="file"
                accept=".pdf,.docx,.png,.jpg,.jpeg"
                onChange={(e) => handlePickedFile(e.target.files?.[0] ?? null)}
                className="hidden"
              />
            </label>
          </div>
        ) : (
          <label className="block cursor-pointer space-y-2">
            <UploadCloud className="mx-auto h-10 w-10 text-sky-700" />
            <p className="text-sm font-bold text-slate-900">
              Drop a corporate policy, Regulament Intern, or SOP here (PDF / DOCX)
            </p>
            <p className="text-xs text-slate-500">
              Up to 15 MB • Romanian &amp; English layout-aware OCR supported
            </p>
            <span className="mt-2 inline-block rounded-xl bg-slate-900 px-4 py-2 text-xs font-bold text-white transition hover:bg-sky-700">
              Browse Files
            </span>
            <input
              type="file"
              accept=".pdf,.docx,.png,.jpg,.jpeg"
              onChange={(e) => handlePickedFile(e.target.files?.[0] ?? null)}
              className="hidden"
            />
          </label>
        )}
      </div>

      {/* Policy Title & Language */}
      <div className="grid gap-4 rounded-2xl border border-slate-300/80 bg-white p-5 shadow-2xs sm:grid-cols-3">
        <div className="sm:col-span-2">
          <label
            htmlFor="policy-title"
            className="block text-xs font-bold uppercase tracking-wide text-slate-600"
          >
            Policy / SOP Title
          </label>
          <input
            id="policy-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Politica de Securitate IT — 2026"
            className="mt-1.5 w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm text-slate-900 focus:border-sky-600 focus:outline-none focus:ring-1 focus:ring-sky-600"
          />
        </div>

        <div>
          <label
            htmlFor="policy-lang"
            className="block text-xs font-bold uppercase tracking-wide text-slate-600"
          >
            Document Language
          </label>
          <select
            id="policy-lang"
            value={languageHint}
            onChange={(e) =>
              setLanguageHint(e.target.value as "auto" | "ro" | "en")
            }
            className="mt-1.5 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-900"
          >
            <option value="auto">Auto-Detect (RO / EN)</option>
            <option value="ro">Romanian (RO)</option>
            <option value="en">English (EN)</option>
          </select>
        </div>
      </div>

      {/* Document Category Cards + Compliance Framework Checkboxes */}
      <div className="grid gap-5 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-300/80 bg-white p-5 shadow-2xs">
          <h2 className="text-xs font-bold uppercase tracking-wide text-slate-500">
            1. Document Category
          </h2>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            {POLICY_CATEGORIES.map((cat) => {
              const active = category === cat;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => handleCategorySelect(cat)}
                  className={`rounded-xl border p-3 text-left transition ${
                    active
                      ? "border-sky-600 bg-sky-50 ring-1 ring-sky-600"
                      : "border-slate-200 bg-slate-50/50 hover:border-slate-300 hover:bg-white"
                  }`}
                >
                  <p className="text-xs font-bold text-slate-900">
                    {POLICY_CATEGORY_META[cat].label}
                  </p>
                  <p className="mt-0.5 text-[11px] leading-snug text-slate-500">
                    {POLICY_CATEGORY_META[cat].subtitle}
                  </p>
                </button>
              );
            })}
          </div>
        </section>

        <section className="flex flex-col justify-between rounded-2xl border border-slate-300/80 bg-white p-5 shadow-2xs space-y-4">
          <div>
            <h2 className="text-xs font-bold uppercase tracking-wide text-slate-500">
              2. Target Compliance Frameworks (Multi-Select)
            </h2>
            <div className="mt-3 space-y-2">
              {COMPLIANCE_FRAMEWORKS.map((fw) => {
                const checked = selectedFrameworks.includes(fw);
                const meta = COMPLIANCE_FRAMEWORK_META[fw];
                return (
                  <button
                    key={fw}
                    type="button"
                    onClick={() => toggleFramework(fw)}
                    className={`flex w-full items-start gap-2.5 rounded-xl border p-3 text-left transition ${
                      checked
                        ? "border-sky-600 bg-sky-50/80"
                        : "border-slate-200 bg-white hover:bg-slate-50"
                    }`}
                  >
                    {checked ? (
                      <CheckSquare className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" />
                    ) : (
                      <Square className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-bold text-slate-900">
                          {meta.label}
                        </span>
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                          {meta.reference}
                        </span>
                      </div>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        {meta.description}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Cross-Document Contradiction Toggle */}
          <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/60 p-3">
            <input
              type="checkbox"
              checked={checkCrossDoc}
              onChange={(e) => setCheckCrossDoc(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-slate-300 text-sky-700 focus:ring-sky-600"
            />
            <div className="text-xs">
              <span className="inline-flex items-center gap-1 font-bold text-slate-900">
                <GitCompareArrows className="h-3.5 w-3.5 text-amber-700" />
                Check for contradictions against existing policies in this
                workspace
              </span>
              <p className="mt-0.5 text-[11px] text-slate-600">
                Compares normative obligations against all previously audited
                policies using BAAI/bge-m3 + NLI verification.
              </p>
            </div>
          </label>
        </section>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-semibold text-red-700">
          {error}
        </div>
      )}

      {stageMessage && (
        <div className="flex items-center gap-2.5 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-xs font-semibold text-sky-900">
          <Loader2 className="h-4 w-4 animate-spin text-sky-700" />
          <span>{stageMessage}</span>
        </div>
      )}

      <div className="flex justify-end">
        <button
          type="submit"
          disabled={submitting || !file}
          className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-6 py-3 text-sm font-bold text-white shadow-sm transition hover:bg-sky-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Running Corporate Audit...
            </>
          ) : (
            <>
              <UploadCloud className="h-4 w-4 text-amber-400" />
              Run 6-Stage Policy Audit
            </>
          )}
        </button>
      </div>
    </form>
  );
}
