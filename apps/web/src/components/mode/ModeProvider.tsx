"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import type { AppMode } from "@clauzaguard/shared";

const STORAGE_KEY = "clauzaguard_mode";

interface ModeContextValue {
  mode: AppMode;
  isBusiness: boolean;
  isSwitching: boolean;
  switchMode: (nextMode: AppMode) => Promise<void>;
}

const ModeContext = createContext<ModeContextValue | null>(null);

function resolveRouteMode(pathname: string | null): AppMode | null {
  if (!pathname) return null;
  if (pathname === "/business" || pathname.startsWith("/business/")) {
    return "business";
  }
  if (
    pathname === "/" ||
    pathname === "/dashboard" ||
    pathname.startsWith("/dashboard/") ||
    pathname.startsWith("/scan/")
  ) {
    return "consumer";
  }
  return null;
}

export function ModeProvider({
  initialMode,
  isAuthenticated,
  children,
}: {
  initialMode: AppMode;
  isAuthenticated: boolean;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [mode, setMode] = useState<AppMode>(
    () => resolveRouteMode(pathname) ?? initialMode,
  );
  const [isSwitching, setIsSwitching] = useState(false);

  // Sync active mode with route pathname & root <html data-mode="..."> attribute
  useEffect(() => {
    const routeMode = resolveRouteMode(pathname);
    let effectiveMode: AppMode = routeMode ?? initialMode;

    if (!routeMode && typeof window !== "undefined") {
      const stored = window.localStorage.getItem(STORAGE_KEY);
      if (stored === "business" || stored === "consumer") {
        effectiveMode = stored;
      }
    }

    setMode(effectiveMode);
    document.documentElement.dataset.mode = effectiveMode;

    if (routeMode && typeof window !== "undefined") {
      window.localStorage.setItem(STORAGE_KEY, routeMode);
    }
  }, [pathname, initialMode]);

  const switchMode = useCallback(
    async (nextMode: AppMode) => {
      if (nextMode === mode && resolveRouteMode(pathname) === nextMode) {
        return;
      }

      setIsSwitching(true);
      setMode(nextMode);
      document.documentElement.dataset.mode = nextMode;

      if (typeof window !== "undefined") {
        window.localStorage.setItem(STORAGE_KEY, nextMode);
      }

      // Persist User.preferredMode in PostgreSQL when authenticated (non-blocking UX)
      if (isAuthenticated) {
        try {
          await fetch("/api/user/mode", {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ mode: nextMode }),
          });
        } catch {
          // Keep client transition responsive even if network is transiently slow
        }
      }

      const targetPath =
        nextMode === "business"
          ? "/business/dashboard"
          : isAuthenticated
            ? "/dashboard"
            : "/";
      router.push(targetPath);
      setIsSwitching(false);
    },
    [isAuthenticated, mode, pathname, router],
  );

  const value = useMemo<ModeContextValue>(
    () => ({
      mode,
      isBusiness: mode === "business",
      isSwitching,
      switchMode,
    }),
    [mode, isSwitching, switchMode],
  );

  return <ModeContext.Provider value={value}>{children}</ModeContext.Provider>;
}

export function useWorkspaceMode(): ModeContextValue {
  const ctx = useContext(ModeContext);
  if (!ctx) {
    throw new Error("useWorkspaceMode must be used inside ModeProvider");
  }
  return ctx;
}
