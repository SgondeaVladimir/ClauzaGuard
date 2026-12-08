"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Building2, ShieldCheck } from "lucide-react";
import { SignOutButton } from "@/components/auth/SignOutButton";
import { useWorkspaceMode } from "@/components/mode/ModeProvider";
import { WorkspaceModeSwitch } from "@/components/mode/WorkspaceModeSwitch";

interface AppHeaderProps {
  user: {
    name?: string | null;
    email: string;
  } | null;
}

export function AppHeader({ user }: AppHeaderProps) {
  const pathname = usePathname();
  const { isBusiness } = useWorkspaceMode();

  return (
    <header
      className={`sticky top-0 z-30 border-b backdrop-blur transition-colors ${
        isBusiness
          ? "border-slate-800 bg-[#0B1120]/95 text-slate-100"
          : "border-slate-200 bg-white/95 text-slate-900"
      }`}
    >
      {/* Subtle 3px Business Mode top accent strip */}
      {isBusiness && <div className="cg-business-accent-bar w-full" />}

      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-4">
          <Link
            href={isBusiness ? "/business/dashboard" : "/"}
            className="flex items-center gap-2.5"
          >
            <span
              className={`flex h-9 w-9 items-center justify-center rounded-lg shadow-xs ${
                isBusiness
                  ? "bg-sky-600/20 text-sky-400 ring-1 ring-sky-500/40"
                  : "bg-slate-900 text-emerald-400"
              }`}
            >
              {isBusiness ? (
                <Building2 className="h-5 w-5" />
              ) : (
                <ShieldCheck className="h-5 w-5" />
              )}
            </span>
            <div className="leading-tight">
              <div className="flex items-center gap-2">
                <span
                  className={`block text-base font-bold tracking-tight ${
                    isBusiness ? "text-white" : "text-slate-900"
                  }`}
                >
                  ClauzaGuard
                </span>
                {isBusiness && (
                  <span className="rounded bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-extrabold uppercase tracking-wider text-amber-300 ring-1 ring-amber-400/40">
                    BUSINESS
                  </span>
                )}
              </div>
              <span
                className={`block text-[11px] font-medium ${
                  isBusiness ? "text-slate-400" : "text-slate-500"
                }`}
              >
                {isBusiness
                  ? "Corporate Policy & GRC Auditor"
                  : "RO & EU Contract Guard"}
              </span>
            </div>
          </Link>

          {/* Global Personal | Business Mode Switcher on authenticated sessions */}
          {user && <WorkspaceModeSwitch />}
        </div>

        <nav className="flex items-center gap-2 text-sm font-medium">
          {isBusiness ? (
            <>
              <Link
                href="/business/dashboard"
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  pathname === "/business/dashboard"
                    ? "bg-sky-600/25 text-sky-300 ring-1 ring-sky-500/40"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                Policy Library
              </Link>
              <Link
                href="/business/upload"
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  pathname === "/business/upload"
                    ? "bg-sky-600/25 text-sky-300 ring-1 ring-sky-500/40"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                Audit Policy
              </Link>
              <Link
                href="/business/contradictions"
                className={`hidden rounded-lg px-3 py-1.5 text-xs font-semibold transition sm:inline-block ${
                  pathname === "/business/contradictions"
                    ? "bg-sky-600/25 text-sky-300 ring-1 ring-sky-500/40"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                Contradictions
              </Link>
            </>
          ) : (
            <>
              <Link
                href="/"
                className="rounded-lg px-3 py-1.5 text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
              >
                New Audit
              </Link>
              <Link
                href="/dashboard"
                className="rounded-lg px-3 py-1.5 text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
              >
                Dashboard
              </Link>
            </>
          )}

          {user ? (
            <div className="flex items-center gap-2.5 pl-1">
              <span
                className={`hidden rounded-full px-3 py-1 text-xs font-semibold md:inline ${
                  isBusiness
                    ? "border border-slate-700 bg-slate-800 text-slate-200"
                    : "bg-slate-100 text-slate-700"
                }`}
              >
                {user.name || user.email}
              </span>
              <SignOutButton variant={isBusiness ? "dark" : "light"} />
            </div>
          ) : (
            <>
              <Link
                href="/auth/login"
                className="rounded-lg px-3 py-1.5 text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
              >
                Sign In
              </Link>
              <Link
                href="/auth/signup"
                className="rounded-lg bg-slate-900 px-3.5 py-1.5 text-white shadow-xs transition hover:bg-slate-800"
              >
                Create Account
              </Link>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
