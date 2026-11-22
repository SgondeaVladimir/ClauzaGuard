import type { Metadata } from "next";
import { headers } from "next/headers";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";
import { LEGAL_DISCLAIMER } from "@clauzaguard/shared";
import { SignOutButton } from "@/components/auth/SignOutButton";
import { auth } from "@/lib/auth";
import "./globals.css";

export const metadata: Metadata = {
  title: "ClauzaGuard — EU & Romanian Fine Print Contract Detector",
  description:
    "Privacy-first AI contract auditor grounded in Romanian and EU consumer protection legislation.",
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  let session = null;
  try {
    session = await auth.api.getSession({ headers: await headers() });
  } catch {
    session = null;
  }

  return (
    <html lang="en">
      <body className="min-h-screen flex flex-col bg-slate-50 text-slate-900 antialiased">
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
            <Link href="/" className="flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-slate-900 text-emerald-400 shadow-xs">
                <ShieldCheck className="h-5 w-5" />
              </span>
              <div className="leading-tight">
                <span className="block text-base font-bold tracking-tight text-slate-900">
                  ClauzaGuard
                </span>
                <span className="block text-[11px] font-medium text-slate-500">
                  RO &amp; EU Contract Guard
                </span>
              </div>
            </Link>

            <nav className="flex items-center gap-2.5 text-sm font-medium">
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

              {session ? (
                <div className="flex items-center gap-2.5 pl-1">
                  <span className="hidden rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700 md:inline">
                    {session.user.name || session.user.email}
                  </span>
                  <SignOutButton />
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

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
          {children}
        </main>

        <footer className="border-t border-slate-200 bg-white">
          <div className="mx-auto max-w-7xl space-y-1 px-4 py-4 text-xs text-slate-500 sm:px-6">
            <p>{LEGAL_DISCLAIMER.ro}</p>
            <p className="text-slate-400">{LEGAL_DISCLAIMER.en}</p>
          </div>
        </footer>
      </body>
    </html>
  );
}
