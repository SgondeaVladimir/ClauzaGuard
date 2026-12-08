"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import {
  Building2,
  FileCheck2,
  GitCompareArrows,
  LayoutGrid,
  Lock,
  Plus,
  UploadCloud,
  X,
} from "lucide-react";
import {
  COMPLIANCE_FRAMEWORK_META,
  COMPLIANCE_FRAMEWORKS,
  type ComplianceFramework,
} from "@clauzaguard/shared";

export interface BusinessWorkspaceItem {
  id: string;
  name: string;
  industry: string | null;
  defaultFrameworks: ComplianceFramework[];
  policyCount: number;
  openContradictionCount: number;
}

interface BusinessShellProps {
  workspaces: BusinessWorkspaceItem[];
  activeWorkspace: BusinessWorkspaceItem;
  children: React.ReactNode;
}

export function BusinessShell({
  workspaces: initialWorkspaces,
  activeWorkspace: initialActive,
  children,
}: BusinessShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const [workspaces, setWorkspaces] =
    useState<BusinessWorkspaceItem[]>(initialWorkspaces);
  const [selectedId, setSelectedId] = useState<string>(initialActive.id);
  const [showCreateModal, setShowCreateModal] = useState(false);

  // Create workspace form state
  const [name, setName] = useState("");
  const [industry, setIndustry] = useState("");
  const [selectedFrameworks, setSelectedFrameworks] = useState<
    ComplianceFramework[]
  >(["NIS2_RO", "ISO_27001_2022"]);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const activeWorkspace =
    workspaces.find((w) => w.id === selectedId) ?? initialActive;

  function toggleFramework(fw: ComplianceFramework) {
    setSelectedFrameworks((prev) =>
      prev.includes(fw)
        ? prev.length > 1
          ? prev.filter((item) => item !== fw)
          : prev
        : [...prev, fw],
    );
  }

  async function handleCreateWorkspace(e: React.FormEvent) {
    e.preventDefault();
    setCreateError(null);
    setCreating(true);
    try {
      const res = await fetch("/api/business/workspaces", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: name.trim(),
          industry: industry.trim() || null,
          defaultFrameworks: selectedFrameworks,
        }),
      });
      const data = (await res.json()) as {
        workspace?: {
          id: string;
          name: string;
          industry: string | null;
          defaultFrameworks: ComplianceFramework[];
          _count?: { policies: number; contradictions: number };
        };
        error?: string;
      };
      if (!res.ok || !data.workspace) {
        throw new Error(data.error || "Could not create workspace.");
      }
      const nextItem: BusinessWorkspaceItem = {
        id: data.workspace.id,
        name: data.workspace.name,
        industry: data.workspace.industry,
        defaultFrameworks: data.workspace.defaultFrameworks,
        policyCount: data.workspace._count?.policies ?? 0,
        openContradictionCount: data.workspace._count?.contradictions ?? 0,
      };
      setWorkspaces((prev) => [...prev, nextItem]);
      setSelectedId(nextItem.id);
      setName("");
      setIndustry("");
      setShowCreateModal(false);
      router.refresh();
    } catch (err) {
      setCreateError(
        err instanceof Error ? err.message : "Failed to create workspace.",
      );
    } finally {
      setCreating(false);
    }
  }

  const navItems = [
    {
      href: "/business/dashboard",
      label: "Policy Library",
      icon: LayoutGrid,
      badge: activeWorkspace.policyCount,
    },
    {
      href: "/business/upload",
      label: "Audit Policy / SOP",
      icon: UploadCloud,
      badge: null,
    },
    {
      href: "/business/contradictions",
      label: "Contradictions",
      icon: GitCompareArrows,
      badge: activeWorkspace.openContradictionCount,
    },
  ];

  return (
    <div className="space-y-5">
      {/* Compact Business Context Status Bar */}
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-300/80 bg-white px-4 py-3 shadow-2xs">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-900 text-sky-400">
              <Building2 className="h-4 w-4" />
            </span>
            <div>
              <div className="flex items-center gap-2">
                <select
                  aria-label="Active Corporate Workspace"
                  value={activeWorkspace.id}
                  onChange={(e) => setSelectedId(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs font-bold text-slate-900 focus:border-sky-600 focus:outline-none focus:ring-1 focus:ring-sky-600"
                >
                  {workspaces.map((ws) => (
                    <option key={ws.id} value={ws.id}>
                      {ws.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => setShowCreateModal(true)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-600 transition hover:border-sky-300 hover:bg-sky-50 hover:text-sky-800"
                >
                  <Plus className="h-3 w-3" />
                  New
                </button>
              </div>
              {activeWorkspace.industry && (
                <p className="mt-0.5 text-[11px] text-slate-500">
                  {activeWorkspace.industry}
                </p>
              )}
            </div>
          </div>

          <div className="hidden h-7 w-px bg-slate-200 sm:block" />

          {/* Target Frameworks Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              Target Frameworks:
            </span>
            {activeWorkspace.defaultFrameworks.map((fw) => (
              <span
                key={fw}
                className="rounded-md border border-sky-200 bg-sky-50 px-2 py-0.5 text-[11px] font-bold text-sky-900"
              >
                {COMPLIANCE_FRAMEWORK_META[fw]?.shortLabel ?? fw}
              </span>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <span className="hidden items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-semibold text-slate-600 lg:inline-flex">
            <Lock className="h-3 w-3 text-sky-700" />
            Isolated Corporate Workspace
          </span>
          <Link
            href="/business/upload"
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-bold text-white shadow-xs transition hover:bg-sky-700"
          >
            <Plus className="h-3.5 w-3.5 text-amber-400" />
            Audit Policy / SOP
          </Link>
        </div>
      </section>

      {/* Main Layout: Compact Enterprise Sidebar + Content */}
      <div className="grid gap-5 lg:grid-cols-12">
        <aside className="lg:col-span-3 xl:col-span-2">
          <nav
            aria-label="Business Mode Navigation"
            className="flex flex-row gap-1.5 overflow-x-auto rounded-2xl border border-slate-300/80 bg-white p-2 shadow-2xs lg:flex-col"
          >
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive =
                pathname === item.href ||
                (item.href === "/business/dashboard" &&
                  pathname?.startsWith("/business/policies"));
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex shrink-0 items-center justify-between gap-2 rounded-xl px-3 py-2 text-xs font-semibold transition ${
                    isActive
                      ? "bg-slate-900 text-white shadow-2xs"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  <span className="inline-flex items-center gap-2">
                    <Icon
                      className={`h-4 w-4 ${
                        isActive ? "text-sky-400" : "text-slate-400"
                      }`}
                    />
                    {item.label}
                  </span>
                  {typeof item.badge === "number" && (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                        isActive
                          ? "bg-sky-500/25 text-sky-200"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </Link>
              );
            })}

            <div className="mt-2 hidden border-t border-slate-100 pt-2.5 lg:block">
              <div className="rounded-xl bg-slate-50 p-2.5 text-[11px] text-slate-600">
                <div className="flex items-center gap-1.5 font-bold text-slate-800">
                  <FileCheck2 className="h-3.5 w-3.5 text-sky-700" />
                  Zero Consumer Overlap
                </div>
                <p className="mt-1 leading-relaxed text-[10px] text-slate-500">
                  Policies, compliance matrices, and contradictions are stored
                  in dedicated corporate tables isolated from personal contracts.
                </p>
              </div>
            </div>
          </nav>
        </aside>

        <div className="min-w-0 lg:col-span-9 xl:col-span-10">{children}</div>
      </div>

      {/* Create Workspace Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-slate-900">
                Create Corporate Workspace
              </h2>
              <button
                type="button"
                onClick={() => setShowCreateModal(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form
              onSubmit={(e) => void handleCreateWorkspace(e)}
              className="mt-4 space-y-4"
            >
              <div>
                <label className="block text-xs font-bold text-slate-700">
                  Workspace Name
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Acme SRL — IT & Compliance"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-600 focus:outline-none focus:ring-1 focus:ring-sky-600"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700">
                  Industry (optional)
                </label>
                <input
                  type="text"
                  value={industry}
                  onChange={(e) => setIndustry(e.target.value)}
                  placeholder="e.g. IT, Healthcare, Finance, Logistics"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-sky-600 focus:outline-none focus:ring-1 focus:ring-sky-600"
                />
              </div>

              <div>
                <span className="block text-xs font-bold text-slate-700">
                  Default Compliance Frameworks
                </span>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  {COMPLIANCE_FRAMEWORKS.map((fw) => {
                    const checked = selectedFrameworks.includes(fw);
                    return (
                      <button
                        key={fw}
                        type="button"
                        onClick={() => toggleFramework(fw)}
                        className={`rounded-xl border px-2.5 py-2 text-left text-xs font-semibold transition ${
                          checked
                            ? "border-sky-500 bg-sky-50 text-sky-900"
                            : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                        }`}
                      >
                        {COMPLIANCE_FRAMEWORK_META[fw].label}
                      </button>
                    );
                  })}
                </div>
              </div>

              {createError && (
                <p className="rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
                  {createError}
                </p>
              )}

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creating}
                  className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-bold text-white transition hover:bg-sky-700 disabled:opacity-50"
                >
                  {creating ? "Creating..." : "Create Workspace"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
