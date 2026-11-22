"use client";

import { getRiskBand } from "@clauzaguard/shared";

interface RiskGaugeProps {
  score: number;
  language?: string;
}

export function RiskGauge({ score, language = "ro" }: RiskGaugeProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(score)));
  const band = getRiskBand(clamped);

  const colorMap = {
    LOW: {
      stroke: "#10b981",
      bg: "bg-emerald-50 text-emerald-700 ring-emerald-200",
      labelRo: "Risc Scăzut",
      labelEn: "Low Risk",
    },
    MODERATE: {
      stroke: "#f59e0b",
      bg: "bg-amber-50 text-amber-800 ring-amber-200",
      labelRo: "Risc Moderat",
      labelEn: "Moderate Risk",
    },
    HIGH: {
      stroke: "#ef4444",
      bg: "bg-red-50 text-red-700 ring-red-200",
      labelRo: "Risc Ridicat",
      labelEn: "High Risk",
    },
  }[band];

  const radius = 56;
  const circumference = Math.PI * radius;
  const dashOffset = circumference - (clamped / 100) * circumference;

  return (
    <div className="flex flex-col items-center">
      <div className="relative h-28 w-44">
        <svg viewBox="0 0 140 82" className="h-full w-full overflow-visible">
          <path
            d="M 14 70 A 56 56 0 0 1 126 70"
            fill="none"
            stroke="#e2e8f0"
            strokeWidth="12"
            strokeLinecap="round"
          />
          <path
            d="M 14 70 A 56 56 0 0 1 126 70"
            fill="none"
            stroke={colorMap.stroke}
            strokeWidth="12"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
            className="transition-all duration-700 ease-out"
          />
        </svg>
        <div className="absolute inset-x-0 bottom-1 flex flex-col items-center">
          <span className="text-3xl font-extrabold tracking-tight text-slate-900">
            {clamped}
          </span>
          <span className="text-[11px] font-medium text-slate-400">
            / 100
          </span>
        </div>
      </div>

      <span
        className={`mt-1 inline-flex items-center rounded-full px-3 py-0.5 text-xs font-semibold ring-1 ${colorMap.bg}`}
      >
        {language === "en" ? colorMap.labelEn : colorMap.labelRo}
      </span>
    </div>
  );
}
