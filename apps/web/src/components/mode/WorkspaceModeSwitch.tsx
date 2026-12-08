"use client";

import { Building2, ShieldCheck } from "lucide-react";
import { useWorkspaceMode } from "@/components/mode/ModeProvider";

export function WorkspaceModeSwitch() {
  const { mode, isBusiness, isSwitching, switchMode } = useWorkspaceMode();

  return (
    <div
      role="tablist"
      aria-label="ClauzaGuard Workspace Mode"
      className={`inline-flex items-center rounded-full p-1 text-xs font-semibold transition ${
        isBusiness
          ? "border border-slate-700 bg-slate-900/90 shadow-inner"
          : "border border-slate-200 bg-slate-100/90 shadow-inner"
      }`}
    >
      <button
        type="button"
        role="tab"
        aria-selected={mode === "consumer"}
        disabled={isSwitching}
        onClick={() => void switchMode("consumer")}
        title="Consumer Contracts — Personal Mode"
        className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 transition ${
          mode === "consumer"
            ? "bg-white text-slate-900 shadow-xs ring-1 ring-emerald-500/30"
            : isBusiness
              ? "text-slate-400 hover:text-slate-100"
              : "text-slate-500 hover:text-slate-900"
        }`}
      >
        <ShieldCheck
          className={`h-3.5 w-3.5 ${
            mode === "consumer" ? "text-emerald-600" : "text-current"
          }`}
        />
        <span>Personal</span>
      </button>

      <button
        type="button"
        role="tab"
        aria-selected={mode === "business"}
        disabled={isSwitching}
        onClick={() => void switchMode("business")}
        title="Corporate Policies & SOPs — Business Mode"
        className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 transition ${
          mode === "business"
            ? "bg-sky-600 text-white shadow-xs ring-1 ring-sky-400/50"
            : "text-slate-600 hover:text-slate-900"
        }`}
      >
        <Building2
          className={`h-3.5 w-3.5 ${
            mode === "business" ? "text-amber-300" : "text-current"
          }`}
        />
        <span>Business</span>
      </button>
    </div>
  );
}
