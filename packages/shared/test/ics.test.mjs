import assert from "node:assert/strict";
import test from "node:test";
import {
  addMonthsUtc,
  formatIsoDateUtc,
  generateIcsCalendar,
  parseIsoDateUtc,
  resolveDeadlineDates,
} from "../dist/ics.js";

test("addMonthsUtc clamps month-end dates safely across non-leap and leap years", () => {
  const jan31NonLeap = parseIsoDateUtc("2027-01-31");
  assert.ok(jan31NonLeap);
  assert.equal(formatIsoDateUtc(addMonthsUtc(jan31NonLeap, 1)), "2027-02-28");

  const jan31Leap = parseIsoDateUtc("2028-01-31");
  assert.ok(jan31Leap);
  assert.equal(formatIsoDateUtc(addMonthsUtc(jan31Leap, 1)), "2028-02-29");
  assert.equal(formatIsoDateUtc(addMonthsUtc(jan31Leap, 12)), "2029-01-31");
});

test("resolveDeadlineDates computes relative offsets from user-picked Start Date and sorts chronologically", () => {
  const radar = {
    contract_type: "RENTAL_LEASE",
    detected_start_date: null,
    detected_end_date: null,
    lock_in_months: 12,
    auto_renews: true,
    auto_renewal_notice_days: 60,
    payment_due_day: 5,
    needs_start_date_input: true,
    deadlines: [
      {
        id: "deposit-return-check",
        event_type: "DEPOSIT_RETURN",
        title: "Security Deposit Refund Check (+15 days)",
        description: "Check full refund.",
        urgency: "IMPORTANT",
        anchor: "END_DATE",
        exact_date: null,
        offset_days: 15,
        offset_months: 0,
        relative_label: "15 days after contract end",
        source_snippet: null,
      },
      {
        id: "auto-renewal-cutoff",
        event_type: "AUTO_RENEWAL_CUTOFF",
        title: "Cancel Before Auto-Renewal Cutoff (-60 days)",
        description: "Send written non-renewal notice.",
        urgency: "CRITICAL",
        anchor: "END_DATE",
        exact_date: null,
        offset_days: -60,
        offset_months: 0,
        relative_label: "60 days prior to expiration",
        source_snippet: "Contractul se prelungește automat cu 60 de zile...",
      },
      {
        id: "lock-in-end",
        event_type: "LOCK_IN_END",
        title: "Initial Term Ends (12 months)",
        description: "12-month term ends.",
        urgency: "IMPORTANT",
        anchor: "START_DATE",
        exact_date: null,
        offset_days: 0,
        offset_months: 12,
        relative_label: "12 months after start date",
        source_snippet: null,
      },
    ],
  };

  const resolved = resolveDeadlineDates(radar, "2026-10-01", "2026-12-01");
  assert.equal(resolved.effectiveStartDate, "2026-10-01");
  assert.equal(resolved.effectiveEndDate, "2027-10-01");
  assert.deepEqual(
    resolved.events.map((e) => [e.id, e.computed_date]),
    [
      ["auto-renewal-cutoff", "2027-08-02"],
      ["lock-in-end", "2027-10-01"],
      ["deposit-return-check", "2027-10-16"],
    ],
  );
  assert.equal(resolved.events[0].is_estimated_from_picker, true);
  assert.equal(resolved.events[0].days_from_today, 244);
});

test("generateIcsCalendar emits valid RFC 5545 VCALENDAR with CRLF, VALARM triggers, and disclaimer", () => {
  const radar = {
    contract_type: "TERMS_OF_SERVICE",
    detected_start_date: "2026-11-27",
    detected_end_date: "2027-10-01",
    lock_in_months: null,
    auto_renews: true,
    auto_renewal_notice_days: 30,
    payment_due_day: null,
    needs_start_date_input: false,
    deadlines: [
      {
        id: "withdrawal-14d",
        event_type: "WITHDRAWAL_DEADLINE",
        title: "14-Day Withdrawal Ends",
        description: "Under GEO 34/2014, you may withdraw within 14 days; no fees.",
        urgency: "CRITICAL",
        anchor: "START_DATE",
        exact_date: null,
        offset_days: 14,
        offset_months: 0,
        relative_label: "14 days after start",
        source_snippet: "14-day withdrawal, no penalty",
      },
    ],
  };

  const { events } = resolveDeadlineDates(radar, "2026-11-27", "2026-12-01");
  assert.equal(events[0].computed_date, "2026-12-11");

  const ics = generateIcsCalendar({
    documentTitle: "Online Shop, Terms; v2",
    events,
    language: "en",
  });

  // CRLF line endings per RFC 5545
  assert.ok(ics.includes("\r\n"));
  assert.ok(!ics.replaceAll("\r\n", "").includes("\n"));

  // Required calendar structure
  assert.ok(ics.startsWith("BEGIN:VCALENDAR\r\n"));
  assert.ok(ics.trimEnd().endsWith("END:VCALENDAR"));
  assert.ok(ics.includes("DTSTART;VALUE=DATE:20261211\r\n"));
  assert.ok(ics.includes("DTEND;VALUE=DATE:20261212\r\n"));

  // CRITICAL urgency gets both 7-day and 1-day VALARM reminders
  assert.ok(ics.includes("TRIGGER:-P7D\r\n"));
  assert.ok(ics.includes("TRIGGER:-P1D\r\n"));

  // Escaped comma & semicolon and unfolded legal disclaimer
  const unfolded = ics.replaceAll("\r\n ", "");
  assert.ok(unfolded.includes("Online Shop\\, Terms\\; v2"));
  assert.ok(unfolded.includes("not official legal advice"));
});
