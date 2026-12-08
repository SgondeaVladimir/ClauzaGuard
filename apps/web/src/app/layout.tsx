import type { Metadata } from "next";
import { headers } from "next/headers";
import { toAppMode, type AppMode } from "@clauzaguard/shared";
import { AppFooter } from "@/components/mode/AppFooter";
import { AppHeader } from "@/components/mode/AppHeader";
import { ModeProvider } from "@/components/mode/ModeProvider";
import { auth } from "@/lib/auth";
import { prisma } from "@/lib/prisma";
import "./globals.css";

export const metadata: Metadata = {
  title: "ClauzaGuard — EU & Romanian Fine Print & Policy Auditor",
  description:
    "Privacy-first AI contract & corporate policy auditor grounded in Romanian and EU legislation.",
};

const MODE_INIT_SCRIPT = `(function(){try{var p=window.location.pathname;var m=p==='/business'||p.indexOf('/business/')===0?'business':(p==='/'||p==='/dashboard'||p.indexOf('/dashboard/')===0||p.indexOf('/scan/')===0?'consumer':localStorage.getItem('clauzaguard_mode'));if(m==='business'||m==='consumer'){document.documentElement.dataset.mode=m;}}catch(e){}})();`;

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  let session = null;
  let initialMode: AppMode = "consumer";

  try {
    session = await auth.api.getSession({ headers: await headers() });
    if (session) {
      const dbUser = await prisma.user.findUnique({
        where: { id: session.user.id },
        select: { preferredMode: true },
      });
      initialMode = toAppMode(dbUser?.preferredMode);
    }
  } catch {
    session = null;
  }

  return (
    <html lang="en" data-mode={initialMode} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: MODE_INIT_SCRIPT }} />
      </head>
      <body className="min-h-screen flex flex-col antialiased">
        <ModeProvider
          initialMode={initialMode}
          isAuthenticated={Boolean(session)}
        >
          <AppHeader
            user={
              session
                ? { name: session.user.name, email: session.user.email }
                : null
            }
          />

          <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
            {children}
          </main>

          <AppFooter />
        </ModeProvider>
      </body>
    </html>
  );
}
