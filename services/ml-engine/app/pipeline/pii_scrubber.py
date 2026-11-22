"""Stage 2: Local Privacy-First Romanian & EU PII Scrubber.

Detects and masks sensitive personal data locally before any text leaves
the Python container:
- Romanian CNP (13 digits, calendar & modulo-11 checksum validated) -> [CNP_REDACTED]
- Romanian IBAN (RO + 2 check digits + 4 bank letters + 16 alnum) -> [IBAN_REDACTED]
- Email addresses -> [EMAIL_REDACTED]
- Romanian phone numbers (+40 / 0040 / 07xx / 02xx / 03xx) -> [PHONE_REDACTED]
- Romanian ID card (CI/BI) series & number (e.g. seria RX nr. 123456) -> [ID_REDACTED]

Raw PII values are held strictly in volatile memory for optional request-scoped
restoration and are never written to logs or serialized representations.
"""

from __future__ import annotations

import calendar
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger("clauzaguard.pii_scrubber")

_CNP_CONTROL_KEY = (2, 7, 9, 1, 4, 6, 3, 5, 8, 2, 7, 9)
_VALID_COUNTY_CODES = set(range(1, 49)) | {51, 52, 70}

_CNP_CANDIDATE_RE = re.compile(r"(?<!\d)([1-9]\d{12})(?!\d)")

# Matches compact or whitespace/hyphen-grouped Romanian IBAN (24 alphanumeric chars)
_RO_IBAN_RE = re.compile(
    r"(?<![A-Za-z0-9])(RO\d{2}(?:[\s-]?[A-Z0-9]{4}){5})(?![A-Za-z0-9])",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})(?![A-Za-z0-9._%+-])"
)

# Romanian mobile (07xx) and landline (02xx / 03xx) with optional +40 / 0040 prefix
_RO_PHONE_RE = re.compile(
    r"(?<!\d)"
    r"((?:\+40|0040|0)[\s.\-()]*(?:7\d{2}|[23]\d{2})[\s.\-()]*\d{3}[\s.\-()]*\d{3})"
    r"(?!\d)"
)

# Romanian CI / BI with explicit legal context (e.g. "seria RX nr. 123456", "C.I. seria KT, nr. 654321")
_RO_CI_CONTEXTUAL_RE = re.compile(
    r"(?i)\b(?:C\.?\s*I\.?|B\.?\s*I\.?|carte(?:a)?\s+de\s+identitate|buletin(?:ul)?|seria)"
    r"(?:\s*[,:\-]?\s*(?:seria))?"
    r"\s*[,:\-]?\s*([A-Z]{2})\s*[,:\-]?\s*(?:nr\.?\s*)?(\d{6})\b"
)

# Standalone Romanian CI series + 6-digit number (e.g. "RX 123456" or "KT654321")
_RO_CI_STANDALONE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2}\s?\d{6})(?![A-Za-z0-9])")


def validate_romanian_cnp(cnp: str) -> bool:
    """Validate a 13-digit Romanian CNP including sex, date, county, and modulo-11 check digit."""
    if len(cnp) != 13 or not cnp.isdigit():
        return False

    sex = int(cnp[0])
    if sex < 1 or sex > 9:
        return False

    yy = int(cnp[1:3])
    mm = int(cnp[3:5])
    dd = int(cnp[5:7])
    jj = int(cnp[7:9])
    nnn = int(cnp[9:12])
    control = int(cnp[12])

    if mm < 1 or mm > 12 or dd < 1 or nnn == 0:
        return False

    if jj not in _VALID_COUNTY_CODES:
        return False

    century_map = {1: 1900, 2: 1900, 3: 1800, 4: 1800, 5: 2000, 6: 2000}
    if sex in century_map:
        full_year = century_map[sex] + yy
        max_day = calendar.monthrange(full_year, mm)[1]
    else:
        # Residents / foreign citizens (7, 8, 9) may belong to 1900s or 2000s
        max_day = 29 if mm == 2 else calendar.monthrange(2001, mm)[1]

    if dd > max_day:
        return False

    weighted_sum = sum(int(cnp[idx]) * weight for idx, weight in enumerate(_CNP_CONTROL_KEY))
    remainder = weighted_sum % 11
    expected_control = 1 if remainder == 10 else remainder
    return control == expected_control


def validate_romanian_iban(iban: str) -> bool:
    """Validate a Romanian IBAN (RO + 22 chars) using the ISO 7064 Mod-97-10 checksum."""
    compact = re.sub(r"[\s-]+", "", iban).upper()
    if not re.fullmatch(r"RO\d{2}[A-Z]{4}[A-Z0-9]{16}", compact):
        return False

    rearranged = compact[4:] + compact[:4]
    numeric_parts: list[str] = []
    for ch in rearranged:
        if ch.isdigit():
            numeric_parts.append(ch)
        else:
            numeric_parts.append(str(ord(ch) - ord("A") + 10))
    return int("".join(numeric_parts)) % 97 == 1


@dataclass(slots=True)
class RedactedOccurrence:
    """Volatile in-memory record of a single redacted token."""

    pii_type: str
    placeholder: str
    _original_value: str = field(repr=False)

    def __repr__(self) -> str:
        return f"RedactedOccurrence(pii_type={self.pii_type!r}, placeholder={self.placeholder!r})"


@dataclass
class PIIScrubResult:
    """Result of local PII redaction. Never exposes raw PII via repr/logging."""

    redacted_text: str
    redacted_count: int
    counts_by_type: dict[str, int]
    _occurrences: list[RedactedOccurrence] = field(default_factory=list, repr=False)

    def restore(self, text: str) -> str:
        """Restore placeholders back to original values strictly in local volatile memory."""
        restored = text
        for occ in self._occurrences:
            restored = restored.replace(occ.placeholder, occ._original_value, 1)
        return restored

    def summary(self) -> dict[str, int]:
        """Log-safe summary of redacted entity counts."""
        return dict(self.counts_by_type)


class PIIScrubber:
    """Deterministic local PII redactor for Romanian and English contracts."""

    def __init__(self, *, strict_iban_checksum: bool = False) -> None:
        self.strict_iban_checksum = strict_iban_checksum

    def scrub_text(self, text: str) -> PIIScrubResult:
        if not text:
            return PIIScrubResult(
                redacted_text="",
                redacted_count=0,
                counts_by_type={},
                _occurrences=[],
            )

        occurrences: list[RedactedOccurrence] = []
        counts: dict[str, int] = {}

        def _record(pii_type: str, placeholder: str, raw_value: str) -> str:
            counts[pii_type] = counts.get(pii_type, 0) + 1
            occurrences.append(
                RedactedOccurrence(
                    pii_type=pii_type,
                    placeholder=placeholder,
                    _original_value=raw_value,
                )
            )
            return placeholder

        redacted = text

        # 1. Romanian IBANs first (prevents inner digits from colliding with phone/CNP patterns)
        def _replace_iban(match: re.Match[str]) -> str:
            raw = match.group(1)
            compact = re.sub(r"[\s-]+", "", raw).upper()
            if not re.fullmatch(r"RO\d{2}[A-Z]{4}[A-Z0-9]{16}", compact):
                return raw
            if self.strict_iban_checksum and not validate_romanian_iban(compact):
                return raw
            return _record("IBAN", "[IBAN_REDACTED]", raw)

        redacted = _RO_IBAN_RE.sub(_replace_iban, redacted)

        # 2. Email addresses
        def _replace_email(match: re.Match[str]) -> str:
            raw = match.group(1)
            return _record("EMAIL", "[EMAIL_REDACTED]", raw)

        redacted = _EMAIL_RE.sub(_replace_email, redacted)

        # 3. Romanian CNPs (strictly checksum-validated via modulo-11)
        def _replace_cnp(match: re.Match[str]) -> str:
            raw = match.group(1)
            if not validate_romanian_cnp(raw):
                return raw
            return _record("CNP", "[CNP_REDACTED]", raw)

        redacted = _CNP_CANDIDATE_RE.sub(_replace_cnp, redacted)

        # 4. Romanian phone numbers
        def _replace_phone(match: re.Match[str]) -> str:
            raw = match.group(1)
            digits_only = re.sub(r"\D+", "", raw)
            # Valid Romanian phone lengths: 10 digits (0xxxxxxxxx), 11 digits (40xxxxxxxxx), 13 (0040xxxxxxxxx)
            if len(digits_only) not in {10, 11, 13}:
                return raw
            return _record("PHONE", "[PHONE_REDACTED]", raw)

        redacted = _RO_PHONE_RE.sub(_replace_phone, redacted)

        # 5. Romanian CI / BI series + 6-digit number (contextual first, then standalone)
        def _replace_ci_contextual(match: re.Match[str]) -> str:
            full = match.group(0)
            # Preserve the leading label (e.g. "C.I. seria ") while redacting the identifier itself
            series_start = match.start(1) - match.start(0)
            number_end = match.end(2) - match.start(0)
            raw_id = full[series_start:number_end]
            _record("ID", "[ID_REDACTED]", raw_id)
            return f"{full[:series_start]}[ID_REDACTED]{full[number_end:]}"

        redacted = _RO_CI_CONTEXTUAL_RE.sub(_replace_ci_contextual, redacted)

        def _replace_ci_standalone(match: re.Match[str]) -> str:
            raw = match.group(1)
            # Guard against already-redacted placeholders or non-uppercase series
            if not raw[:2].isupper():
                return raw
            return _record("ID", "[ID_REDACTED]", raw)

        redacted = _RO_CI_STANDALONE_RE.sub(_replace_ci_standalone, redacted)

        total = sum(counts.values())
        if total > 0:
            logger.info("Redacted %d PII tokens locally: %s", total, counts)

        return PIIScrubResult(
            redacted_text=redacted,
            redacted_count=total,
            counts_by_type=counts,
            _occurrences=occurrences,
        )
