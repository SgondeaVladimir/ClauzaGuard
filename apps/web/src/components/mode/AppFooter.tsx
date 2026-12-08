"use client";

import { BUSINESS_AUDIT_DISCLAIMER, LEGAL_DISCLAIMER } from "@clauzaguard/shared";
import { useWorkspaceMode } from "@/components/mode/ModeProvider";

export function AppFooter() {
  const { isBusiness } = useWorkspaceMode();
  const disclaimer = isBusiness ? BUSINESS_AUDIT_DISCLAIMER : LEGAL_DISCLAIMER;

  return (
    <footer
      className={`border-t transition-colors ${
        isBusiness
          ? "border-slate-300 bg-slate-100 text-slate-600"
          : "border-slate-200 bg-white text-slate-500"
      }`}
    >
      <div className="mx-auto max-w-7xl space-y-1 px-4 py-4 text-xs sm:px-6">
        <p>{disclaimer.ro}</p>
        <p className={isBusiness ? "text-slate-500" : "text-slate-400"}>
          {disclaimer.en}
        </p>
      </div>
    </footer>
  );
}
