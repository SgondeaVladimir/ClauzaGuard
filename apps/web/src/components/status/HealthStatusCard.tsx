"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Database,
  RefreshCw,
  Server,
  Sparkles,
  XCircle,
} from "lucide-react";
import type { HealthResponse } from "@clauzaguard/shared";

export function HealthStatusCard() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [httpStatus, setHttpStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/health", { cache: "no-store" });
      setHttpStatus(res.status);
      const data = (await res.json()) as HealthResponse;
      setHealth(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to reach /api/health",
      );
      setHealth(null);
      setHttpStatus(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchHealth();
  }, [fetchHealth]);

  const rows = health
    ? [
        {
          key: "postgres",
          label: "PostgreSQL 16",
          icon: Database,
          check: health.services.postgres,
        },
        {
          key: "pgvector",
          label: "pgvector Extension",
          icon: Sparkles,
          check: health.services.pgvector,
        },
        {
          key: "mlEngine",
          label: "FastAPI ML Engine",
          icon: Server,
          check: health.services.mlEngine,
        },
      ]
    : [];

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Activity className="h-5 w-5 text-slate-700" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              System Connectivity (GET /api/health)
            </h2>
            <p className="text-xs text-slate-500">
              Verifies PostgreSQL, pgvector, and Python FastAPI ML Engine.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {httpStatus !== null && (
            <span
              className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                httpStatus === 200
                  ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                  : "bg-amber-50 text-amber-800 ring-1 ring-amber-200"
              }`}
            >
              HTTP {httpStatus}
            </span>
          )}
          <button
            type="button"
            onClick={() => void fetchHealth()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            />
            Re-check
          </button>
        </div>
      </div>

      {error && (
        <div className="mt-4 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        {loading && !health
          ? [1, 2, 3].map((idx) => (
              <div
                key={idx}
                className="h-24 animate-pulse rounded-xl border border-slate-100 bg-slate-50"
              />
            ))
          : rows.map(({ key, label, icon: Icon, check }) => {
              const ok = check.status === "ok";
              return (
                <div
                  key={key}
                  className={`rounded-xl border p-4 ${
                    ok
                      ? "border-emerald-200 bg-emerald-50/40"
                      : "border-red-200 bg-red-50/40"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-2 text-sm font-semibold text-slate-800">
                      <Icon className="h-4 w-4 text-slate-600" />
                      {label}
                    </span>
                    {ok ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    ) : (
                      <XCircle className="h-4 w-4 text-red-600" />
                    )}
                  </div>
                  <p className="mt-2 text-xs text-slate-600 break-words">
                    {check.details ?? (ok ? "Connected" : "Unavailable")}
                  </p>
                  <p className="mt-1.5 text-[11px] font-medium text-slate-400">
                    {check.latencyMs} ms
                  </p>
                </div>
              );
            })}
      </div>
    </section>
  );
}
