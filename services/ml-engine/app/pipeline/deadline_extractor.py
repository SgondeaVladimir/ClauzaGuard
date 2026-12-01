"""Deadline & Auto-Renewal Radar Extractor.

Deterministically extracts critical contract dates, lock-in periods, auto-renewal
cancellation cutoffs, 14-day statutory withdrawal windows, deposit return checks,
and recurring monthly payment days from Romanian and English contracts.

Handles both:
- Explicit calendar dates (e.g. `01.01.2027`, `15 ianuarie 2027`, `October 1, 2027`)
- Relative windows (e.g. `60 de zile înainte de expirare`, `12 luni`, `14-day withdrawal`),
  emitting anchor-relative offsets (`START_DATE` / `END_DATE`) so the frontend UI can
  recalculate exact dates instantaneously whenever the user picks a Contract Start Date
  and export RFC 5545 `.ics` reminders.
"""

from __future__ import annotations

import calendar
import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.pipeline.classifier import _fold_diacritics


class DeadlineEvent(BaseModel):
    id: str
    event_type: Literal[
        "WITHDRAWAL_DEADLINE",
        "AUTO_RENEWAL_CUTOFF",
        "LOCK_IN_END",
        "DEPOSIT_RETURN",
        "EARLY_EXIT_NOTICE",
        "CONTRACT_START",
        "CUSTOM_DATE",
    ]
    title: str
    description: str
    urgency: Literal["CRITICAL", "IMPORTANT", "INFO"]
    anchor: Literal["EXACT_DATE", "START_DATE", "END_DATE"]
    exact_date: str | None = None
    offset_days: int = 0
    offset_months: int = 0
    relative_label: str
    source_snippet: str | None = None


class DeadlineRadarResult(BaseModel):
    contract_type: str
    detected_start_date: str | None = None
    detected_end_date: str | None = None
    lock_in_months: int | None = None
    auto_renews: bool = False
    auto_renewal_notice_days: int | None = None
    payment_due_day: int | None = None
    needs_start_date_input: bool = False
    deadlines: list[DeadlineEvent] = Field(default_factory=list)


_MONTH_MAP: dict[str, int] = {
    # Romanian
    "ianuarie": 1,
    "ian": 1,
    "februarie": 2,
    "feb": 2,
    "martie": 3,
    "mar": 3,
    "aprilie": 4,
    "apr": 4,
    "mai": 5,
    "iunie": 6,
    "iun": 6,
    "iulie": 7,
    "iul": 7,
    "august": 8,
    "aug": 8,
    "septembrie": 9,
    "sept": 9,
    "sep": 9,
    "octombrie": 10,
    "oct": 10,
    "noiembrie": 11,
    "nov": 11,
    "decembrie": 12,
    "dec": 12,
    # English
    "january": 1,
    "jan": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}

_NUMBER_WORDS: dict[str, int] = {
    # Romanian (diacritic-folded)
    "un": 1,
    "o": 1,
    "unu": 1,
    "doi": 2,
    "doua": 2,
    "trei": 3,
    "patru": 4,
    "cinci": 5,
    "sase": 6,
    "sapte": 7,
    "opt": 8,
    "noua": 9,
    "zece": 10,
    "doisprezece": 12,
    "douasprezece": 12,
    "paisprezece": 14,
    "cincisprezece": 15,
    "optsprezece": 18,
    "douazeci": 20,
    "douazeci si patru": 24,
    "treizeci": 30,
    "saizeci": 60,
    "nouazeci": 90,
    # English
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "twelve": 12,
    "fourteen": 14,
    "fifteen": 15,
    "eighteen": 18,
    "twenty": 20,
    "twenty-four": 24,
    "twenty four": 24,
    "thirty": 30,
    "forty-five": 45,
    "sixty": 60,
    "ninety": 90,
}

_NUM_TOKEN = (
    r"(?:\d{1,3}|douazeci\s+si\s+patru|twenty[\-\s]four|forty[\-\s]five|"
    r"douasprezece|doisprezece|paisprezece|cincisprezece|optsprezece|"
    r"treizeci|saizeci|nouazeci|douazeci|twelve|fourteen|fifteen|eighteen|"
    r"thirty|sixty|ninety|twenty|sase|sapte|cinci|patru|trei|doua|doi|"
    r"three|four|five|six|seven|eight|nine|ten|two|one|un|o)"
)

_DMY_DATE_RE = re.compile(r"\b(\d{1,2})[./\-](\d{1,2})[./\-](20\d{2})\b")
_ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b")
_TEXT_DMY_RE = re.compile(
    r"\b(\d{1,2})\s+(" + "|".join(_MONTH_MAP.keys()) + r")\.?\s+(20\d{2})\b",
    re.IGNORECASE,
)
_TEXT_MDY_RE = re.compile(
    r"\b(" + "|".join(_MONTH_MAP.keys()) + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})\b",
    re.IGNORECASE,
)

_START_CONTEXT_RE = re.compile(
    r"(?:incepand\s+cu|de\s+la\s+data|data\s+(?:semnarii|incheierii|intrarii\s+in\s+vigoare)|"
    r"(?:incheiat|semnat)\s+(?:astazi|la\s+data(?:\s+de)?)|"
    r"effective\s+date|commenc(?:ing|es)\s+on|start(?:ing)?\s+(?:date|on)|signed\s+on)",
    re.IGNORECASE,
)
_END_CONTEXT_RE = re.compile(
    r"(?:pana\s+la(?:\s+data\s+de)?|expir[ae][a-z]*\s+(?:la|pe|in|on)|inceteaza\s+la|"
    r"end\s+date|terminates\s+on|valid\s+until|valabil\s+pana\s+la|renewal\s+(?:date|on))",
    re.IGNORECASE,
)

_DURATION_MONTHS_RE = re.compile(
    rf"(?:durata|perioad[ae](?:\s+minima)?(?:\s+initiala)?(?:\s+contractuala)?|termen(?:ul)?\s+initial|"
    rf"initial\s+(?:period|term)|duration|lock[\-\s]?in(?:\s+period)?|minimum\s+term|for\s+a\s+period)"
    rf"[^.\n]{{0,45}}?\b({_NUM_TOKEN})\s*(?:de\s+)?(luni|luna|ani|an|months?|years?)\b",
    re.IGNORECASE,
)
_SIMPLE_MONTH_TERM_RE = re.compile(
    r"\b(\d{1,2})[\-\s]?(?:month|year)[\-\s]?(?:term|contract|lease|lock[\-\s]?in|subscription)\b",
    re.IGNORECASE,
)

_AUTO_RENEWAL_RE = re.compile(
    r"(?:prelungeste\s+automat|reinnoieste\s+automat|prelungire\s+automata|reinnoire\s+automata|"
    r"tacita\s+relocatiune|automatically\s+renew[s]?|auto[\-\s]?renew(?:al|s)?)",
    re.IGNORECASE,
)

_AUTO_RENEWAL_NOTICE_RE = re.compile(
    rf"(?:prelungeste\s+automat|reinnoieste\s+automat|prelungire\s+automata|"
    rf"automatically\s+renew[s]?|auto[\-\s]?renew(?:al|s)?)"
    rf"[^.\n]{{0,160}}?\b({_NUM_TOKEN})\s*(?:de\s+)?(?:zile(?:\s+calendaristice)?|days?)\b",
    re.IGNORECASE,
)

_GENERIC_NOTICE_BEFORE_EXPIRY_RE = re.compile(
    rf"\b({_NUM_TOKEN})\s*(?:de\s+)?(?:zile(?:\s+calendaristice)?|days?)\s+"
    rf"(?:inainte\s+(?:de\s+)?(?:expirare|termen|reinnoire|final)|prior\s+to\s+(?:renewal|expiration|end)|"
    rf"before\s+(?:renewal|expiration|auto[\-\s]?renewal))",
    re.IGNORECASE,
)

_EARLY_EXIT_NOTICE_RE = re.compile(
    rf"(?:preaviz(?:\s+scris)?\s+(?:de\s+)?(?:cel\s+putin\s+|minimum\s+)?|notice\s+period\s+of\s+(?:at\s+least\s+)?)"
    rf"({_NUM_TOKEN})\s*(?:de\s+)?(?:zile(?:\s+calendaristice)?|days?)\b",
    re.IGNORECASE,
)

_DEPOSIT_RETURN_DAYS_RE = re.compile(
    rf"(?:garanti[ae]|depozit(?:ul)?|security\s+deposit)[^.\n]{{0,110}}?"
    rf"(?:restitui[a-z]*|inapoi[a-z]*|return[a-z]*|refund[a-z]*)[^.\n]{{0,65}}?"
    rf"\b({_NUM_TOKEN})\s*(?:de\s+)?(?:zile(?:\s+calendaristice)?|days?)\b",
    re.IGNORECASE,
)

_WITHDRAWAL_MENTION_RE = re.compile(
    r"(?:drept(?:ul)?\s+de\s+retragere|retragere\s+in\s+(?:termen\s+de\s+)?14\s+zile|"
    r"14[\-\s]?day[s]?\s+(?:right\s+of\s+)?withdrawal)",
    re.IGNORECASE,
)

_PAYMENT_DUE_DAY_RE = re.compile(
    r"(?:pana\s+la\s+data\s+de|in\s+ziua\s+de|due\s+on\s+the|by\s+the)\s+(\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(?:a\s+fiecarei\s+luni|of\s+(?:each|every)\s+month)",
    re.IGNORECASE,
)


def _parse_number_token(raw: str) -> int | None:
    cleaned = re.sub(r"\s+", " ", raw.strip().lower())
    if cleaned.isdigit():
        return int(cleaned)
    return _NUMBER_WORDS.get(cleaned)


def _safe_iso_date(year: int, month: int, day: int) -> str | None:
    if year < 2020 or year > 2045 or month < 1 or month > 12 or day < 1:
        return None
    max_day = calendar.monthrange(year, month)[1]
    if day > max_day:
        return None
    return date(year, month, day).isoformat()


def _snippet_around(text: str, start: int, end: int, radius: int = 85) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    snippet = re.sub(r"\s+", " ", text[left:right]).strip()
    if left > 0:
        snippet = f"…{snippet}"
    if right < len(text):
        snippet = f"{snippet}…"
    return snippet


def _extract_explicit_dates(folded: str) -> tuple[str | None, str | None]:
    """Find explicit start/effective date and explicit expiration/end date."""
    candidates: list[tuple[int, int, str]] = []

    for m in _ISO_DATE_RE.finditer(folded):
        iso = _safe_iso_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if iso:
            candidates.append((m.start(), m.end(), iso))

    for m in _DMY_DATE_RE.finditer(folded):
        iso = _safe_iso_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if iso:
            candidates.append((m.start(), m.end(), iso))

    for m in _TEXT_DMY_RE.finditer(folded):
        month = _MONTH_MAP.get(m.group(2).lower())
        if month:
            iso = _safe_iso_date(int(m.group(3)), month, int(m.group(1)))
            if iso:
                candidates.append((m.start(), m.end(), iso))

    for m in _TEXT_MDY_RE.finditer(folded):
        month = _MONTH_MAP.get(m.group(1).lower())
        if month:
            iso = _safe_iso_date(int(m.group(3)), month, int(m.group(2)))
            if iso:
                candidates.append((m.start(), m.end(), iso))

    detected_start: str | None = None
    detected_end: str | None = None

    for start_pos, _end_pos, iso in sorted(candidates, key=lambda x: x[0]):
        ctx_before = folded[max(0, start_pos - 65) : start_pos]
        if _END_CONTEXT_RE.search(ctx_before):
            if detected_end is None:
                detected_end = iso
        elif _START_CONTEXT_RE.search(ctx_before) and detected_start is None:
            detected_start = iso

    # Guard against end date accidentally preceding start date
    if detected_start and detected_end and detected_end <= detected_start:
        detected_end = None

    return detected_start, detected_end


def extract_deadlines(
    *,
    full_text: str,
    contract_type: str,
    language: Literal["ro", "en"],
) -> DeadlineRadarResult:
    """Extract contract dates, lock-in durations, and actionable reminder deadlines."""
    normalized_type = (contract_type or "OTHER").upper().strip()
    # Collapse PDF line wraps so multi-word clauses spanning line breaks still match
    clean_text = re.sub(r"\s+", " ", full_text).strip()
    folded = _fold_diacritics(clean_text)
    is_ro = language == "ro"

    detected_start, detected_end = _extract_explicit_dates(folded)

    # 1. Detect lock-in / initial contract duration in months
    lock_in_months: int | None = None
    duration_snippet: str | None = None
    dur_match = _DURATION_MONTHS_RE.search(folded)
    if dur_match:
        qty = _parse_number_token(dur_match.group(1))
        unit = dur_match.group(2).lower()
        if qty and qty > 0:
            months = qty * 12 if unit.startswith(("an", "year")) else qty
            if 1 <= months <= 120:
                lock_in_months = months
                duration_snippet = _snippet_around(clean_text, dur_match.start(), dur_match.end())
    else:
        simple_match = _SIMPLE_MONTH_TERM_RE.search(folded)
        if simple_match:
            qty = int(simple_match.group(1))
            is_year = "year" in simple_match.group(0).lower()
            months = qty * 12 if is_year else qty
            if 1 <= months <= 120:
                lock_in_months = months
                duration_snippet = _snippet_around(
                    clean_text, simple_match.start(), simple_match.end()
                )

    # 2. Detect auto-renewal + cancellation cutoff window
    auto_renews = bool(_AUTO_RENEWAL_RE.search(folded))
    auto_renewal_notice_days: int | None = None
    renewal_snippet: str | None = None

    ar_match = _AUTO_RENEWAL_NOTICE_RE.search(folded)
    if ar_match:
        days = _parse_number_token(ar_match.group(1))
        if days and 1 <= days <= 180:
            auto_renewal_notice_days = days
            renewal_snippet = _snippet_around(clean_text, ar_match.start(), ar_match.end())
    elif auto_renews:
        gen_match = _GENERIC_NOTICE_BEFORE_EXPIRY_RE.search(folded)
        if gen_match:
            days = _parse_number_token(gen_match.group(1))
            if days and 1 <= days <= 180:
                auto_renewal_notice_days = days
                renewal_snippet = _snippet_around(clean_text, gen_match.start(), gen_match.end())
        else:
            auto_match = _AUTO_RENEWAL_RE.search(folded)
            if auto_match:
                renewal_snippet = _snippet_around(
                    clean_text, auto_match.start(), auto_match.end()
                )

    # 3. Detect deposit return deadline (e.g., 15 days after handover)
    deposit_return_days: int | None = None
    deposit_snippet: str | None = None
    dep_match = _DEPOSIT_RETURN_DAYS_RE.search(folded)
    if dep_match:
        days = _parse_number_token(dep_match.group(1))
        if days and 1 <= days <= 90:
            deposit_return_days = days
            deposit_snippet = _snippet_around(clean_text, dep_match.start(), dep_match.end())

    # 4. Detect early-exit notice rule (e.g., 60 days)
    early_exit_notice_days: int | None = None
    exit_snippet: str | None = None
    exit_match = _EARLY_EXIT_NOTICE_RE.search(folded)
    if exit_match:
        days = _parse_number_token(exit_match.group(1))
        if days and 5 <= days <= 180:
            early_exit_notice_days = days
            exit_snippet = _snippet_around(clean_text, exit_match.start(), exit_match.end())

    # 5. Detect monthly recurring payment day
    payment_due_day: int | None = None
    pay_match = _PAYMENT_DUE_DAY_RE.search(folded)
    if pay_match:
        day_num = int(pay_match.group(1))
        if 1 <= day_num <= 31:
            payment_due_day = day_num

    # Default lock-in to 12 months ONLY when auto-renewal exists without an explicit duration or end date
    if auto_renews and lock_in_months is None and detected_end is None:
        lock_in_months = 12

    # Assemble actionable DeadlineEvents
    deadlines: list[DeadlineEvent] = []

    # A. 14-Day Distance Withdrawal Deadline (OUG 34/2014 Art. 9)
    distance_contract = normalized_type in {
        "TERMS_OF_SERVICE",
        "TELECOM",
        "GYM_SUBSCRIPTION",
    }
    withdrawal_match = _WITHDRAWAL_MENTION_RE.search(folded)
    if distance_contract or withdrawal_match:
        w_snippet = (
            _snippet_around(clean_text, withdrawal_match.start(), withdrawal_match.end())
            if withdrawal_match
            else None
        )
        deadlines.append(
            DeadlineEvent(
                id="withdrawal-14d",
                event_type="WITHDRAWAL_DEADLINE",
                title=(
                    "Ultima zi pentru retragerea legală de 14 zile"
                    if is_ro
                    else "14-Day Statutory Withdrawal Window Ends"
                ),
                description=(
                    "Conform OUG nr. 34/2014 Art. 9, te poți retrage dintr-un contract încheiat online "
                    "sau la distanță în 14 zile calendaristice fără penalități și fără justificare."
                    if is_ro
                    else "Under Romanian GEO 34/2014 / EU Directive 2011/83, you may withdraw from "
                    "distance/online contracts within 14 calendar days without reason or penalty."
                ),
                urgency="CRITICAL",
                anchor="START_DATE",
                offset_days=14,
                relative_label=(
                    "La 14 zile de la semnare / activare"
                    if is_ro
                    else "14 days after start / signing"
                ),
                source_snippet=w_snippet,
            )
        )

    # B. Auto-Renewal Cancellation Cutoff (highest-value money-saving reminder!)
    if auto_renews and (detected_end or lock_in_months):
        cutoff_days = auto_renewal_notice_days or 30
        deadlines.append(
            DeadlineEvent(
                id="auto-renewal-cutoff",
                event_type="AUTO_RENEWAL_CUTOFF",
                title=(
                    f"Termen limită anulare înainte de prelungirea automată (-{cutoff_days} zile)"
                    if is_ro
                    else f"Cancel Before Auto-Renewal Cutoff (-{cutoff_days} days)"
                ),
                description=(
                    f"Trimite notificarea scrisă de neprelungire cu cel puțin {cutoff_days} zile "
                    "înainte de expirarea contractului pentru a evita blocarea într-un nou ciclu contractual."
                    if is_ro
                    else f"Send written non-renewal notice at least {cutoff_days} days before expiration "
                    "to avoid being locked into another automatic contract term."
                ),
                urgency="CRITICAL",
                anchor="END_DATE",
                offset_days=-cutoff_days,
                relative_label=(
                    f"Cu {cutoff_days} zile înainte de expirare"
                    if is_ro
                    else f"{cutoff_days} days prior to expiration"
                ),
                source_snippet=renewal_snippet,
            )
        )

    # C. Contract Expiration / Lock-In End Date
    if detected_end:
        deadlines.append(
            DeadlineEvent(
                id="contract-end",
                event_type="LOCK_IN_END",
                title=(
                    "Data de expirare a contractului"
                    if is_ro
                    else "Contract Expiration / End Date"
                ),
                description=(
                    "Ultima zi a perioadei contractuale menționate în document."
                    if is_ro
                    else "Final day of the contract term specified in the document."
                ),
                urgency="IMPORTANT",
                anchor="EXACT_DATE",
                exact_date=detected_end,
                relative_label=(
                    f"Dată fixă: {detected_end}"
                    if is_ro
                    else f"Fixed date: {detected_end}"
                ),
                source_snippet=duration_snippet,
            )
        )
    elif lock_in_months:
        deadlines.append(
            DeadlineEvent(
                id="lock-in-end",
                event_type="LOCK_IN_END",
                title=(
                    f"Final perioadă contractuală ({lock_in_months} luni)"
                    if is_ro
                    else f"Initial Term / Lock-In Ends ({lock_in_months} months)"
                ),
                description=(
                    f"Expiră perioada inițială de {lock_in_months} luni calculată de la data de început."
                    if is_ro
                    else f"End of the {lock_in_months}-month initial contract period from the start date."
                ),
                urgency="IMPORTANT",
                anchor="START_DATE",
                offset_months=lock_in_months,
                relative_label=(
                    f"La {lock_in_months} luni de la semnare"
                    if is_ro
                    else f"{lock_in_months} months after start date"
                ),
                source_snippet=duration_snippet,
            )
        )

    # D. Deposit Return Verification Reminder (for leases or contracts specifying deposit return)
    if (deposit_return_days or normalized_type == "RENTAL_LEASE") and (
        detected_end or lock_in_months
    ):
        dep_days = deposit_return_days or 15
        deadlines.append(
            DeadlineEvent(
                id="deposit-return-check",
                event_type="DEPOSIT_RETURN",
                title=(
                    f"Verificare restituire garanție (+{dep_days} zile)"
                    if is_ro
                    else f"Security Deposit Refund Check (+{dep_days} days)"
                ),
                description=(
                    f"Verifică primirea integrală a garanției în {dep_days} zile de la predarea locuinței "
                    "(Art. 1821 Cod Civil: fără rețineri pentru uzură normală)."
                    if is_ro
                    else f"Confirm full security deposit refund within {dep_days} days of move-out "
                    "(no deductions allowed for normal wear and tear)."
                ),
                urgency="IMPORTANT",
                anchor="END_DATE",
                offset_days=dep_days,
                relative_label=(
                    f"La {dep_days} zile după predare / expirare"
                    if is_ro
                    else f"{dep_days} days after contract end"
                ),
                source_snippet=deposit_snippet,
            )
        )

    # E. Non-auto-renewal Early Exit Notice Reminder (when explicit notice rule exists without auto-renewal)
    if (
        early_exit_notice_days
        and not auto_renews
        and (detected_end or lock_in_months)
    ):
        deadlines.append(
            DeadlineEvent(
                id="early-exit-notice-window",
                event_type="EARLY_EXIT_NOTICE",
                title=(
                    f"Fereastră preaviz denunțare (-{early_exit_notice_days} zile)"
                    if is_ro
                    else f"Exit Notice Window (-{early_exit_notice_days} days)"
                ),
                description=(
                    f"Dacă nu dorești continuarea contractului la final, notifică în scris cu "
                    f"cel puțin {early_exit_notice_days} zile înainte."
                    if is_ro
                    else f"If you plan not to continue at term end, provide written notice at least "
                    f"{early_exit_notice_days} days in advance."
                ),
                urgency="INFO",
                anchor="END_DATE",
                offset_days=-early_exit_notice_days,
                relative_label=(
                    f"Cu {early_exit_notice_days} zile înainte de expirare"
                    if is_ro
                    else f"{early_exit_notice_days} days before contract end"
                ),
                source_snippet=exit_snippet,
            )
        )

    needs_start_date = detected_start is None and any(
        ev.anchor == "START_DATE" or (ev.anchor == "END_DATE" and detected_end is None)
        for ev in deadlines
    )

    return DeadlineRadarResult(
        contract_type=normalized_type,
        detected_start_date=detected_start,
        detected_end_date=detected_end,
        lock_in_months=lock_in_months,
        auto_renews=auto_renews,
        auto_renewal_notice_days=auto_renewal_notice_days,
        payment_due_day=payment_due_day,
        needs_start_date_input=needs_start_date,
        deadlines=deadlines,
    )
