import type { DeadlineEvent, DeadlineRadar } from "./index";

export interface ResolvedDeadline extends DeadlineEvent {
  computed_date: string | null; // YYYY-MM-DD
  days_from_today: number | null;
  is_estimated_from_picker: boolean;
}

const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

export function parseIsoDateUtc(iso: string): Date | null {
  const m = ISO_DATE_RE.exec(iso.trim());
  if (!m) return null;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  const d = new Date(Date.UTC(year, month - 1, day));
  if (
    d.getUTCFullYear() !== year ||
    d.getUTCMonth() !== month - 1 ||
    d.getUTCDate() !== day
  ) {
    return null;
  }
  return d;
}

export function formatIsoDateUtc(date: Date): string {
  const y = date.getUTCFullYear();
  const m = String(date.getUTCMonth() + 1).padStart(2, "0");
  const d = String(date.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function addDaysUtc(date: Date, days: number): Date {
  const next = new Date(date.getTime());
  next.setUTCDate(next.getUTCDate() + days);
  return next;
}

/** Add calendar months with safe month-end clamping (e.g. Jan 31 + 1m -> Feb 28/29). */
export function addMonthsUtc(date: Date, months: number): Date {
  const year = date.getUTCFullYear();
  const month = date.getUTCMonth();
  const day = date.getUTCDate();

  const targetMonthIndex = month + months;
  const targetYear = year + Math.floor(targetMonthIndex / 12);
  const normalizedMonth = ((targetMonthIndex % 12) + 12) % 12;
  const maxDayInTargetMonth = new Date(
    Date.UTC(targetYear, normalizedMonth + 1, 0),
  ).getUTCDate();

  return new Date(
    Date.UTC(targetYear, normalizedMonth, Math.min(day, maxDayInTargetMonth)),
  );
}

/**
 * Resolve all relative and exact deadlines in a DeadlineRadar against a
 * user-selected (or auto-detected) Contract Start Date (YYYY-MM-DD).
 */
export function resolveDeadlineDates(
  radar: DeadlineRadar,
  userStartDateIso: string,
  referenceTodayIso?: string,
): {
  effectiveStartDate: string | null;
  effectiveEndDate: string | null;
  events: ResolvedDeadline[];
} {
  const startObj =
    parseIsoDateUtc(userStartDateIso) ??
    (radar.detected_start_date
      ? parseIsoDateUtc(radar.detected_start_date)
      : null);

  let endObj: Date | null = radar.detected_end_date
    ? parseIsoDateUtc(radar.detected_end_date)
    : null;

  if (!endObj && startObj && radar.lock_in_months && radar.lock_in_months > 0) {
    endObj = addMonthsUtc(startObj, radar.lock_in_months);
  }

  const todayObj =
    (referenceTodayIso ? parseIsoDateUtc(referenceTodayIso) : null) ??
    parseIsoDateUtc(formatIsoDateUtc(new Date()))!;

  const events: ResolvedDeadline[] = radar.deadlines.map((item) => {
    let resolvedDate: Date | null = null;
    let isEstimated = false;

    if (item.anchor === "EXACT_DATE" && item.exact_date) {
      resolvedDate = parseIsoDateUtc(item.exact_date);
      isEstimated = false;
    } else if (item.anchor === "START_DATE" && startObj) {
      let base = startObj;
      if (item.offset_months) {
        base = addMonthsUtc(base, item.offset_months);
      }
      if (item.offset_days) {
        base = addDaysUtc(base, item.offset_days);
      }
      resolvedDate = base;
      isEstimated =
        !radar.detected_start_date ||
        (Boolean(userStartDateIso) &&
          userStartDateIso !== radar.detected_start_date);
    } else if (item.anchor === "END_DATE" && endObj) {
      let base = endObj;
      if (item.offset_months) {
        base = addMonthsUtc(base, item.offset_months);
      }
      if (item.offset_days) {
        base = addDaysUtc(base, item.offset_days);
      }
      resolvedDate = base;
      isEstimated = !radar.detected_end_date;
    }

    const computedIso = resolvedDate ? formatIsoDateUtc(resolvedDate) : null;
    const daysFromToday = resolvedDate
      ? Math.round(
          (resolvedDate.getTime() - todayObj.getTime()) / (24 * 60 * 60 * 1000),
        )
      : null;

    return {
      ...item,
      computed_date: computedIso,
      days_from_today: daysFromToday,
      is_estimated_from_picker: isEstimated,
    };
  });

  // Sort chronologically (earliest actionable deadline first; undated items last)
  events.sort((a, b) => {
    if (a.computed_date && b.computed_date) {
      return a.computed_date.localeCompare(b.computed_date);
    }
    if (a.computed_date) return -1;
    if (b.computed_date) return 1;
    return 0;
  });

  return {
    effectiveStartDate: startObj ? formatIsoDateUtc(startObj) : null,
    effectiveEndDate: endObj ? formatIsoDateUtc(endObj) : null,
    events,
  };
}

function escapeIcsText(value: string): string {
  return value
    .replace(/\\/g, "\\\\")
    .replace(/\r\n|\r|\n/g, "\\n")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,");
}

function foldIcsLine(line: string): string {
  const maxLen = 73;
  if (line.length <= maxLen) return line;
  const parts: string[] = [];
  let cursor = 0;
  while (cursor < line.length) {
    const chunkSize = cursor === 0 ? maxLen : maxLen - 1;
    const slice = line.slice(cursor, cursor + chunkSize);
    parts.push(cursor === 0 ? slice : ` ${slice}`);
    cursor += chunkSize;
  }
  return parts.join("\r\n");
}

function formatUtcStamp(date: Date): string {
  const y = date.getUTCFullYear();
  const mo = String(date.getUTCMonth() + 1).padStart(2, "0");
  const d = String(date.getUTCDate()).padStart(2, "0");
  const h = String(date.getUTCHours()).padStart(2, "0");
  const mi = String(date.getUTCMinutes()).padStart(2, "0");
  const s = String(date.getUTCSeconds()).padStart(2, "0");
  return `${y}${mo}${d}T${h}${mi}${s}Z`;
}

/**
 * Generate a standard RFC 5545 .ics calendar string compatible with
 * Google Calendar, Apple Calendar, and Microsoft Outlook.
 */
export function generateIcsCalendar(params: {
  documentTitle: string;
  events: ResolvedDeadline[];
  language?: string;
}): string {
  const dtStamp = formatUtcStamp(new Date());
  const calendarName = `ClauzaGuard — ${params.documentTitle}`;
  const disclaimer =
    params.language === "en"
      ? "Informational reminder generated by ClauzaGuard (not official legal advice)."
      : "Reminder informativ generat de ClauzaGuard (nu constituie consultanță juridică oficială).";

  const lines: string[] = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//ClauzaGuard//Deadline & Auto-Renewal Radar//EN",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    `X-WR-CALNAME:${escapeIcsText(calendarName)}`,
  ];

  const exportable = params.events.filter(
    (ev): ev is ResolvedDeadline & { computed_date: string } =>
      Boolean(ev.computed_date),
  );

  for (const ev of exportable) {
    const startDate = parseIsoDateUtc(ev.computed_date);
    if (!startDate) continue;
    const endDate = addDaysUtc(startDate, 1);

    const dtStart = formatIsoDateUtc(startDate).replaceAll("-", "");
    const dtEnd = formatIsoDateUtc(endDate).replaceAll("-", "");
    const uidSlug = ev.id.replace(/[^a-zA-Z0-9_-]/g, "");
    const uid = `clauzaguard-${uidSlug}-${dtStart}@clauzaguard.local`;

    const summary = `[ClauzaGuard] ${ev.title} — ${params.documentTitle}`;
    const descParts = [
      ev.description,
      ev.source_snippet ? `Contract clause: "${ev.source_snippet}"` : "",
      ev.is_estimated_from_picker
        ? "Note: Date calculated from your selected Contract Start Date."
        : "",
      disclaimer,
    ].filter(Boolean);

    lines.push("BEGIN:VEVENT");
    lines.push(`UID:${uid}`);
    lines.push(`DTSTAMP:${dtStamp}`);
    lines.push(`DTSTART;VALUE=DATE:${dtStart}`);
    lines.push(`DTEND;VALUE=DATE:${dtEnd}`);
    lines.push(`SUMMARY:${escapeIcsText(summary)}`);
    lines.push(`DESCRIPTION:${escapeIcsText(descParts.join("\n\n"))}`);
    lines.push(`CATEGORIES:ClauzaGuard,${escapeIcsText(ev.event_type)}`);

    // Built-in reminders: 7 days before + 1 day before critical deadlines
    const triggerDays = ev.urgency === "CRITICAL" ? [7, 1] : [1];
    for (const daysBefore of triggerDays) {
      lines.push("BEGIN:VALARM");
      lines.push("ACTION:DISPLAY");
      lines.push(
        `DESCRIPTION:${escapeIcsText(`Reminder (${daysBefore}d): ${ev.title}`)}`,
      );
      lines.push(`TRIGGER:-P${daysBefore}D`);
      lines.push("END:VALARM");
    }

    lines.push("END:VEVENT");
  }

  lines.push("END:VCALENDAR");
  return lines.map(foldIcsLine).join("\r\n") + "\r\n";
}
