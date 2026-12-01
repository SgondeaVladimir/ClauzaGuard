"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CalendarClock,
  CalendarPlus,
  Check,
  Clock,
  Download,
  RefreshCw,
} from "lucide-react";
import {
  formatIsoDateUtc,
  generateIcsCalendar,
  parseIsoDateUtc,
  resolveDeadlineDates,
  type DeadlineRadar,
  type ResolvedDeadline,
} from "@clauzaguard/shared";

interface DeadlineRadarPanelProps {
  radar: DeadlineRadar;
  documentTitle: string;
  language: string;
}

function formatReadableDate(iso: string, isRo: boolean): string {
  const parsed = parseIsoDateUtc(iso);
  if (!parsed) return iso;
  return new Intl.DateTimeFormat(isRo ? "ro-RO" : "en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}

function formatCountdown(days: number | null, isRo: boolean): string | null {
  if (days === null) return null;
  if (days === 0) return isRo ? "Astăzi" : "Today";
  if (days === 1) return isRo ? "Mâine" : "Tomorrow";
  if (days > 1) return isRo ? `în ${days} zile` : `in ${days} days`;
  const past = Math.abs(days);
  return isRo
    ? `acum ${past} ${past === 1 ? "zi" : "zile"}`
    : `${past} ${past === 1 ? "day" : "days"} ago`;
}

function makeFileSlug(title: string): string {
  const cleaned = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
  return cleaned || "contract";
}

export function DeadlineRadarPanel({
  radar,
  documentTitle,
  language,
}: DeadlineRadarPanelProps) {
  const isRo = language === "ro";
  const todayIso = useMemo(() => formatIsoDateUtc(new Date()), []);

  const [startDate, setStartDate] = useState<string>(
    () => radar.detected_start_date ?? todayIso,
  );
  const [deselectedIds, setDeselectedIds] = useState<Set<string>>(
    () => new Set(),
  );
  const [downloaded, setDownloaded] = useState(false);

  const resolved = useMemo(
    () => resolveDeadlineDates(radar, startDate, todayIso),
    [radar, startDate, todayIso],
  );

  const selectedEvents: ResolvedDeadline[] = useMemo(
    () =>
      resolved.events.filter(
        (ev) => Boolean(ev.computed_date) && !deselectedIds.has(ev.id),
      ),
    [resolved.events, deselectedIds],
  );

  function toggleEvent(id: string) {
    setDeselectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }

  function handleDownloadIcs() {
    if (selectedEvents.length === 0) return;

    const icsContent = generateIcsCalendar({
      documentTitle,
      events: selectedEvents,
      language: isRo ? "ro" : "en",
    });

    const blob = new Blob([icsContent], {
      type: "text/calendar;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `clauzaguard-${makeFileSlug(documentTitle)}-reminders.ics`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);

    setDownloaded(true);
    setTimeout(() => setDownloaded(false), 3000);
  }

  return (
    <div className="space-y-3">
      {/* Radar Overview Header */}
      <div className="rounded-xl border border-sky-200 bg-sky-50/60 p-3.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <CalendarClock className="h-4 w-4 text-sky-700" />
            <h3 className="text-xs font-bold uppercase tracking-wide text-sky-950">
              {isRo
                ? "Radar Termene & Prelungire Automată"
                : "Deadline & Auto-Renewal Radar"}
            </h3>
          </div>
          <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-bold text-sky-800 ring-1 ring-sky-200">
            {resolved.events.length}{" "}
            {isRo
              ? resolved.events.length === 1
                ? "termen"
                : "termene"
              : resolved.events.length === 1
                ? "deadline"
                : "deadlines"}
          </span>
        </div>

        {/* Summary Chips */}
        <div className="mt-2.5 flex flex-wrap gap-1.5">
          {radar.lock_in_months && (
            <span className="inline-flex items-center gap-1 rounded-md bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-700 ring-1 ring-slate-200">
              <Clock className="h-3 w-3 text-sky-600" />
              {isRo
                ? `Durată: ${radar.lock_in_months} luni`
                : `Term: ${radar.lock_in_months} months`}
            </span>
          )}
          {radar.auto_renews && (
            <span className="inline-flex items-center gap-1 rounded-md bg-red-100 px-2 py-0.5 text-[11px] font-bold text-red-800">
              <RefreshCw className="h-3 w-3" />
              {isRo ? "Prelungire automată" : "Auto-renews"}
              {radar.auto_renewal_notice_days
                ? ` (-${radar.auto_renewal_notice_days}d)`
                : ""}
            </span>
          )}
          {radar.payment_due_day && (
            <span className="inline-flex items-center gap-1 rounded-md bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-700 ring-1 ring-slate-200">
              {isRo
                ? `Plată lunară: ziua ${radar.payment_due_day}`
                : `Monthly payment: day ${radar.payment_due_day}`}
            </span>
          )}
        </div>
      </div>

      {resolved.events.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50 p-5 text-center text-xs text-slate-600">
          {isRo
            ? "Nu au fost detectate termene critice, perioade de blocare sau clauze de prelungire automată în acest document."
            : "No critical deadlines, lock-in terms, or auto-renewal windows were detected in this file."}
        </div>
      ) : (
        <>
          {/* Contract Start / Signing Date Picker */}
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-2xs space-y-2.5">
            {radar.needs_start_date_input && (
              <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] leading-relaxed text-amber-900">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                <span>
                  {isRo
                    ? "Nu am găsit o dată de semnare în document — alege data de început de mai jos pentru a calcula termenele exacte."
                    : "No signing date found in this file — pick your Contract Start Date below to calculate exact reminder dates."}
                </span>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="clauzaguard-start-date"
                className="text-xs font-bold text-slate-700"
              >
                {isRo
                  ? "Data semnării / începerii contractului"
                  : "Contract Start / Signing Date"}
              </label>

              <div className="flex items-center gap-1.5">
                <input
                  id="clauzaguard-start-date"
                  type="date"
                  value={startDate}
                  onChange={(e) => {
                    if (e.target.value) setStartDate(e.target.value);
                  }}
                  className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-900 focus:border-sky-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
                />
                <button
                  type="button"
                  onClick={() =>
                    setStartDate(radar.detected_start_date ?? todayIso)
                  }
                  className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-600 transition hover:bg-slate-100"
                >
                  {radar.detected_start_date
                    ? isRo
                      ? "Detectată"
                      : "Detected"
                    : isRo
                      ? "Azi"
                      : "Today"}
                </button>
              </div>
            </div>

            {resolved.effectiveStartDate && resolved.effectiveEndDate && (
              <p className="text-[11px] text-slate-500">
                {isRo ? "Interval calculat: " : "Computed term: "}
                <strong className="text-slate-700">
                  {formatReadableDate(resolved.effectiveStartDate, isRo)}
                </strong>{" "}
                →{" "}
                <strong className="text-slate-700">
                  {formatReadableDate(resolved.effectiveEndDate, isRo)}
                </strong>
              </p>
            )}
          </div>

          {/* One-Click .ics Export Button */}
          <div className="rounded-xl border border-slate-200 bg-slate-900 p-3 text-white shadow-xs">
            <button
              type="button"
              disabled={selectedEvents.length === 0}
              onClick={handleDownloadIcs}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-bold text-slate-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {downloaded ? (
                <>
                  <Check className="h-4 w-4" />
                  {isRo
                    ? "Fișier .ics descărcat! Deschide-l pentru import"
                    : "Downloaded .ics! Open to import reminders"}
                </>
              ) : (
                <>
                  <Download className="h-4 w-4" />
                  {isRo
                    ? `Descarcă Remindere Calendar (.ics) — ${selectedEvents.length}`
                    : `Download Calendar Reminders (.ics) — ${selectedEvents.length}`}
                </>
              )}
            </button>
            <p className="mt-1.5 flex items-center justify-center gap-1 text-[10px] text-slate-300">
              <CalendarPlus className="h-3 w-3 text-emerald-400" />
              {isRo
                ? "Compatibil Google Calendar, Apple Calendar & Outlook (alerte -7 zile și -1 zi)"
                : "Works with Google Calendar, Apple Calendar & Outlook (-7d & -1d alerts)"}
            </p>
          </div>

          {/* Chronological Timeline */}
          <ol className="relative space-y-2.5 before:absolute before:bottom-3 before:left-[15px] before:top-3 before:w-0.5 before:bg-slate-200">
            {resolved.events.map((ev) => {
              const isChecked = !deselectedIds.has(ev.id);
              const isCritical = ev.urgency === "CRITICAL";
              const isImportant = ev.urgency === "IMPORTANT";
              const countdown = formatCountdown(ev.days_from_today, isRo);

              return (
                <li key={ev.id} className="relative pl-9">
                  <span
                    className={`absolute left-[9px] top-4 h-3.5 w-3.5 rounded-full border-2 border-white shadow-2xs ${
                      isCritical
                        ? "bg-red-500"
                        : isImportant
                          ? "bg-sky-500"
                          : "bg-slate-400"
                    }`}
                  />

                  <article
                    className={`rounded-xl border p-3.5 shadow-2xs transition ${
                      !isChecked
                        ? "border-slate-200 bg-slate-50/70 opacity-65"
                        : isCritical
                          ? "border-red-200 bg-white hover:border-red-300"
                          : "border-slate-200 bg-white hover:border-sky-300"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <label className="flex cursor-pointer items-center gap-2">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => toggleEvent(ev.id)}
                          className="h-3.5 w-3.5 rounded border-slate-300 text-slate-900 focus:ring-slate-900"
                        />
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                            isCritical
                              ? "bg-red-100 text-red-700"
                              : isImportant
                                ? "bg-sky-100 text-sky-800"
                                : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {isCritical
                            ? isRo
                              ? "Critic"
                              : "Critical"
                            : isImportant
                              ? isRo
                                ? "Important"
                                : "Important"
                              : "Info"}
                        </span>
                      </label>

                      <div className="text-right">
                        {ev.computed_date ? (
                          <div className="flex flex-wrap items-center justify-end gap-1.5">
                            <span className="text-xs font-extrabold text-slate-900">
                              {formatReadableDate(ev.computed_date, isRo)}
                            </span>
                            {countdown && (
                              <span
                                className={`rounded-md px-1.5 py-0.5 text-[10px] font-bold ${
                                  ev.days_from_today !== null &&
                                  ev.days_from_today < 0
                                    ? "bg-slate-100 text-slate-500"
                                    : ev.days_from_today !== null &&
                                        ev.days_from_today <= 30
                                      ? "bg-amber-100 text-amber-800"
                                      : "bg-emerald-50 text-emerald-700"
                                }`}
                              >
                                {countdown}
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-[11px] font-medium text-slate-400">
                            {isRo ? "Alege data de început" : "Pick start date"}
                          </span>
                        )}
                      </div>
                    </div>

                    <h4 className="mt-2 text-sm font-bold text-slate-900">
                      {ev.title}
                    </h4>

                    <p className="mt-1 text-xs leading-relaxed text-slate-600">
                      {ev.description}
                    </p>

                    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px] font-medium text-slate-500">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5">
                        {ev.relative_label}
                      </span>
                      {ev.is_estimated_from_picker && (
                        <span className="rounded bg-amber-50 px-1.5 py-0.5 text-amber-800">
                          {isRo
                            ? "Calculat din data aleasă"
                            : "Calculated from Start Date"}
                        </span>
                      )}
                    </div>

                    {ev.source_snippet && (
                      <p className="mt-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] italic leading-snug text-slate-500">
                        &ldquo;{ev.source_snippet}&rdquo;
                      </p>
                    )}
                  </article>
                </li>
              );
            })}
          </ol>
        </>
      )}
    </div>
  );
}
