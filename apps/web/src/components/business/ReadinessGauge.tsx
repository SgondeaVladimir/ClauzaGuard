"use client";

import { getReadinessBand } from "@clauzaguard/shared";

interface ReadinessGaugeProps {
  score: number;
  compliance: number;
  clarity: number;
  consistency: number;
  governance: number;
  language?: string;
}

export function ReadinessGauge({
  score,
  compliance,
  clarity,
  consistency,
  governance,
  language = "ro",
}: ReadinessGaugeProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(score)));
  const band = getReadinessBand(clamped);
  const isRo = language === "ro";

  const radius = 46;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (clamped / 100) * circumference;

  const strokeColor =
    band === "AUDIT_READY"
      ? "#059669" // emerald-600
      : band === "MODERATE_GAPS"
        ? "#d97706" // amber-600
        : "#dc2626"; // red-600

  const badgeClass =
    band === "AUDIT_READY"
      ? "bg-emerald-50 text-emerald-800 ring-emerald-200"
      : band === "MODERATE_GAPS"
        ? "bg-amber-50 text-amber-800 ring-amber-200"
        : "bg-red-50 text-red-800 ring-red-200";

  const bandLabel =
    band === "AUDIT_READY"
      ? isRo
        ? "Pregătit de Audit"
        : "Audit-Ready"
      : band === "MODERATE_GAPS"
        ? isRo
          ? "Lacune Moderate"
          : "Moderate Gaps"
        : isRo
          ? "Lacune Critice"
          : "Critical Gaps";

  const subBars = [
    {
      label: isRo ? "Conformitate Cadre (45%)" : "Framework Compliance (45%)",
      value: compliance,
      barColor: "bg-sky-600",
    },
    {
      label: isRo ? "Claritate & Responsabilitate (25%)" : "Clarity & Accountability (25%)",
      value: clarity,
      barColor: "bg-indigo-600",
    },
    {
      label: isRo ? "Consistență Politici (15%)" : "Policy Consistency (15%)",
      value: consistency,
      barColor: "bg-emerald-600",
    },
    {
      label: isRo ? "Igienă Guvernanță (15%)" : "Governance Hygiene (15%)",
      value: governance,
      barColor: "bg-amber-500",
    },
  ];

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs">
      <div className="flex flex-col items-center gap-4 sm:flex-row">
        {/* Radial 0-100 Gauge */}
        <div className="flex flex-col items-center shrink-0">
          <div className="relative h-28 w-28">
            <svg className="h-full w-full -rotate-90" viewBox="0 0 112 112">
              <circle
                cx="56"
                cy="56"
                r={radius}
                fill="none"
                stroke="#e2e8f0"
                strokeWidth="10"
              />
              <circle
                cx="56"
                cy="56"
                r={radius}
                fill="none"
                stroke={strokeColor}
                strokeWidth="10"
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={dashOffset}
                className="transition-all duration-700"
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-2xl font-extrabold text-slate-900">
                {clamped}
              </span>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                / 100
              </span>
            </div>
          </div>

          <span
            className={`mt-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-bold ring-1 ${badgeClass}`}
          >
            {bandLabel}
          </span>
        </div>

        {/* 4 Sub-Score Progress Bars */}
        <div className="w-full flex-1 space-y-2.5">
          {subBars.map((bar) => {
            const pct = Math.max(0, Math.min(100, Math.round(bar.value)));
            return (
              <div key={bar.label} className="space-y-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-semibold text-slate-700">
                    {bar.label}
                  </span>
                  <span className="font-bold text-slate-900">{pct}/100</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${bar.barColor}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
