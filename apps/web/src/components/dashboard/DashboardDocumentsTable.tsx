"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  ArrowUpRight,
  FileText,
  Lock,
  Search,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { getRiskBand, type RiskBand } from "@clauzaguard/shared";

export interface DashboardDocSummary {
  id: string;
  title: string;
  contractType: string;
  language: string;
  status: string;
  riskScore: number | null;
  totalClauses: number;
  abusiveCount: number;
  cautionCount: number;
  piiRedactedCount: number;
  missingProtectionsCount?: number;
  createdAt: string;
}

export function DashboardDocumentsTable({
  initialDocuments,
}: {
  initialDocuments: DashboardDocSummary[];
}) {
  const router = useRouter();
  const [documents, setDocuments] = useState(initialDocuments);
  const [searchQuery, setSearchQuery] = useState("");
  const [riskFilter, setRiskFilter] = useState<"ALL" | RiskBand>("ALL");
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const visibleDocuments = documents.filter((doc) => {
    const matchesSearch =
      !searchQuery.trim() ||
      doc.title.toLowerCase().includes(searchQuery.trim().toLowerCase()) ||
      doc.contractType.toLowerCase().includes(searchQuery.trim().toLowerCase());
    const matchesRisk =
      riskFilter === "ALL" || getRiskBand(doc.riskScore ?? 0) === riskFilter;
    return matchesSearch && matchesRisk;
  });

  async function handleDelete(docId: string, title: string) {
    const confirmed = window.confirm(
      `Permanently delete "${title}" and shred any stored contract file?`,
    );
    if (!confirmed) return;

    setDeletingId(docId);
    try {
      const res = await fetch(`/api/documents/${docId}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Delete failed");
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
      router.refresh();
    } catch {
      alert("Failed to delete document. Please try again.");
    } finally {
      setDeletingId(null);
    }
  }

  if (documents.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
        <FileText className="mx-auto h-8 w-8 text-slate-400" />
        <h3 className="mt-3 text-base font-bold text-slate-900">
          No scanned contracts yet
        </h3>
        <p className="mt-1 text-sm text-slate-500">
          Upload your first apartment lease, gym subscription, or Terms of
          Service to inspect abusive clauses and statutory citations.
        </p>
        <Link
          href="/"
          className="mt-4 inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-slate-800"
        >
          Audit Your First Contract
        </Link>
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
        <div>
          <h2 className="text-base font-bold text-slate-900">
            Past Contract Audits
          </h2>
          <p className="text-xs text-slate-500">
            Click any audit to open the split-screen PDF viewer, or permanently
            shred your data anytime (GDPR Right to Erasure).
          </p>
        </div>
        <Link
          href="/"
          className="rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-slate-800"
        >
          + New Audit
        </Link>
      </div>

      {/* Search & Risk Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 bg-slate-50/70 px-5 py-3">
        <div className="relative min-w-[220px] flex-1 max-w-sm">
          <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search by contract title or type..."
            className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pr-3 pl-8 text-xs text-slate-800 outline-none focus:border-slate-900"
          />
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["ALL", "All"],
              ["HIGH", "High Risk"],
              ["MODERATE", "Moderate"],
              ["LOW", "Low Risk"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setRiskFilter(key)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                riskFilter === key
                  ? "bg-slate-900 text-white"
                  : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="divide-y divide-slate-100">
        {visibleDocuments.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">
            No contracts match your search or filter.
          </div>
        ) : (
          visibleDocuments.map((doc) => {
          const score = doc.riskScore ?? 0;
          const band = getRiskBand(score);
          const badgeStyle =
            band === "HIGH"
              ? "bg-red-100 text-red-700"
              : band === "MODERATE"
                ? "bg-amber-100 text-amber-800"
                : "bg-emerald-100 text-emerald-700";

          return (
            <div
              key={doc.id}
              className="flex flex-wrap items-center justify-between gap-4 px-5 py-4 transition hover:bg-slate-50/70"
            >
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href={`/scan/${doc.id}`}
                    className="truncate text-sm font-bold text-slate-900 hover:text-emerald-700"
                  >
                    {doc.title}
                  </Link>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${badgeStyle}`}
                  >
                    Risk {score}/100
                  </span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                    {doc.contractType.replaceAll("_", " ")}
                  </span>
                </div>

                <div className="mt-1.5 flex flex-wrap items-center gap-3 text-xs text-slate-500">
                  <span className="inline-flex items-center gap-1 text-red-700 font-medium">
                    <ShieldAlert className="h-3.5 w-3.5" />
                    {doc.abusiveCount} red flags, {doc.cautionCount} cautions
                  </span>
                  {(doc.missingProtectionsCount ?? 0) > 0 && (
                    <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[11px] font-semibold text-indigo-700">
                      {doc.missingProtectionsCount} missing protections
                    </span>
                  )}
                  <span className="inline-flex items-center gap-1 text-emerald-700">
                    <Lock className="h-3 w-3" />
                    {doc.piiRedactedCount} PII masked
                  </span>
                  <span>
                    {new Date(doc.createdAt).toLocaleDateString("en-GB", {
                      day: "2-digit",
                      month: "short",
                      year: "numeric",
                    })}
                  </span>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <Link
                  href={`/scan/${doc.id}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-100"
                >
                  Open Report
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>

                <button
                  type="button"
                  disabled={deletingId === doc.id}
                  onClick={() => void handleDelete(doc.id, doc.title)}
                  className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs font-semibold text-red-700 transition hover:bg-red-100 disabled:opacity-50"
                  title="Delete Document & Shred Data"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  {deletingId === doc.id ? "..." : "Shred"}
                </button>
              </div>
            </div>
          );
          })
        )}
      </div>
    </div>
  );
}
