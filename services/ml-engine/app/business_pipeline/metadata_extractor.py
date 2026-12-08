"""Stage B1: Governance Metadata & Document Hygiene Extractor.

Audits corporate policy headers (Pages 1-2 / key-value metadata tables) and
full-document statutory references deterministically:
- Mandatory governance fields: Document ID, Title, Version, Owner Role,
  Approver Role, Effective Date, Last Reviewed Date, Next Review Date,
  Confidentiality Classification, and Target Audience / Scope.
- Staleness & Review Alerts: flags missing review schedules, overdue next
  review dates, or last review dates older than 12 months.
- Repealed / Outdated Reference Check: flags obsolete laws & standards
  (e.g., ISO 27001:2013, Legea 362/2018 NIS1, Legea 677/2001, CERT-RO).
- Computes deterministic Governance Sub-Score (0-100) for Stage B6.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from app.pipeline.classifier import _fold_diacritics
from app.pipeline.models import ParsedBlock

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

_ISO_DATE_RE = re.compile(r"\b((?:19|20)\d{2})-(\d{1,2})-(\d{1,2})\b")
_DMY_DATE_RE = re.compile(r"\b(\d{1,2})[./\-](\d{1,2})[./\-]((?:19|20)\d{2})\b")
_TEXT_DMY_RE = re.compile(
    r"\b(\d{1,2})\s+(" + "|".join(_MONTH_MAP.keys()) + r")\.?\s+((?:19|20)\d{2})\b",
    re.IGNORECASE,
)
_TEXT_MDY_RE = re.compile(
    r"\b(" + "|".join(_MONTH_MAP.keys()) + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+((?:19|20)\d{2})\b",
    re.IGNORECASE,
)

# Header key-value extraction patterns (matched line-by-line on diacritic-folded header text)
_DOC_ID_RE = re.compile(
    r"(?i)(?:cod(?:\s+document)?|document\s*(?:id|code|no\.?|number)|doc\.?\s*id|identificator)\s*[:\-|]\s*([A-Z0-9][A-Z0-9._/\-]{2,32})"
)
_VERSION_RE = re.compile(
    r"(?i)(?:versiune(?:a)?|version|revizie|revizia|revision|ver\.?)\s*[:\-|]?\s*v?(\d+(?:\.\d+){0,2})\b"
)
_OWNER_RE = re.compile(
    r"(?i)(?:proprietar(?:\s+document|\s+politica)?|document\s+owner|policy\s+owner|owner(?:\s+role)?|"
    r"responsabil(?:\s+document|\s+politica|\s+actualizare)?|intocmit\s+de|elaborat\s+de|author(?:ed\s+by)?)"
    r"\s*[:\-|]\s*([^\n|;]{2,90})"
)
_APPROVER_RE = re.compile(
    r"(?i)(?:aprobat\s+de|aprobator|approved\s+by|approver(?:\s+role)?|avizat\s+de)"
    r"\s*[:\-|]\s*([^\n|;]{2,90})"
)
_EFFECTIVE_DATE_RE = re.compile(
    r"(?i)(?:data\s+intrarii\s+in\s+vigoare|in\s+vigoare\s+de\s+la|valabil\s+de\s+la|effective\s+date|date\s+of\s+issue|data\s+emiterii)"
    r"\s*[:\-|]\s*([^\n|;]{4,45})"
)
_LAST_REVIEW_RE = re.compile(
    r"(?i)(?:data\s+ultimei\s+revizuiri|ultima\s+revizuire|revizuit\s+la|last\s+review(?:ed)?(?:\s+date)?|review\s+date)"
    r"\s*[:\-|]\s*([^\n|;]{4,45})"
)
_NEXT_REVIEW_RE = re.compile(
    r"(?i)(?:data\s+urmatoarei\s+revizuiri|urmatoarea\s+revizuire|revizuire\s+planificata|next\s+review(?:\s+date)?|valid\s+until|expira\s+la)"
    r"\s*[:\-|]\s*([^\n|;]{4,45})"
)
_CLASSIFICATION_LABEL_RE = re.compile(
    r"(?i)(?:clasificare|nivel(?:\s+de)?\s+confidentialitate|confidentiality(?:\s+classification)?|classification)"
    r"\s*[:\-|]\s*([^\n|;]{3,50})"
)
_CLASSIFICATION_VALUE_RE = re.compile(
    r"(?i)\b(strict\s+confidential|restrictionat|restricted|confidential|intern(?:al)?|public)\b"
)
_AUDIENCE_RE = re.compile(
    r"(?i)(?:public\s+tinta|grup\s+tinta|aplicabilitate|domeniu\s+de\s+aplicare|target\s+audience|applicability|scope)"
    r"\s*[:\-|]\s*([^\n|;]{3,140})"
)
_TITLE_LABEL_RE = re.compile(
    r"(?i)(?:titlu(?:l)?(?:\s+documentului)?|document\s+title|policy\s+title)\s*[:\-|]\s*([^\n|]{4,140})"
)


class OutdatedReference(BaseModel):
    """Repealed or superseded statutory/standard reference found in the policy."""

    code: str
    matched_text: str
    replacement: str
    explanation_ro: str
    explanation_en: str


class HygieneFinding(BaseModel):
    """Structured Stage B1 finding (MISSING_METADATA or OUTDATED_REFERENCE)."""

    finding_type: Literal["MISSING_METADATA", "OUTDATED_REFERENCE"]
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    issue_title: str
    explanation: str
    audit_impact: str
    suggested_rewrite: str
    cited_control_code: str | None = None


class PolicyMetadata(BaseModel):
    """Extracted governance header metadata & hygiene audit metrics."""

    document_id: str | None = None
    title: str | None = None
    version: str | None = None
    owner: str | None = None
    approver: str | None = None
    effective_date: str | None = None
    last_reviewed_date: str | None = None
    next_review_date: str | None = None
    classification: str | None = None
    target_audience: str | None = None
    missing_fields: list[str] = Field(default_factory=list)
    is_stale: bool = False
    stale_reason: str | None = None
    outdated_references: list[OutdatedReference] = Field(default_factory=list)
    outdated_reference_labels: list[str] = Field(default_factory=list)
    governance_score: int = Field(ge=0, le=100)
    hygiene_findings: list[HygieneFinding] = Field(default_factory=list)


_OUTDATED_RULES: list[tuple[str, re.Pattern[str], str, str, str]] = [
    (
        "OUTDATED_NIS1_RO",
        re.compile(r"(?i)\b(?:Legea(?:\s+nr\.?)?\s*362\s*/\s*2018|Directiva\s+(?:\(UE\)\s*)?2016/1148|\bNIS\s*1\b)"),
        "OUG nr. 155/2024 & Legea nr. 124/2025 (NIS2)",
        "Legea nr. 362/2018 (NIS1) a fost abrogată și înlocuită de OUG nr. 155/2024, aprobată cu modificări prin Legea nr. 124/2025 (NIS2).",
        "Romanian Law 362/2018 (NIS1) has been repealed and replaced by GEO 155/2024 & Law 124/2025 (NIS2).",
    ),
    (
        "OUTDATED_ISO27001_2013",
        re.compile(r"(?i)\bISO(?:/IEC)?\s*27001\s*:\s*(?:2013|2005)\b"),
        "ISO/IEC 27001:2022",
        "Standardul ISO/IEC 27001:2013 a fost înlocuit de ediția ISO/IEC 27001:2022 (cu perioada de tranziție încheiată în octombrie 2025).",
        "ISO/IEC 27001:2013 has been superseded by ISO/IEC 27001:2022.",
    ),
    (
        "OUTDATED_ISO27002_2013",
        re.compile(r"(?i)\bISO(?:/IEC)?\s*27002\s*:\s*2013\b"),
        "ISO/IEC 27002:2022",
        "Standardul ISO/IEC 27002:2013 a fost înlocuit de ISO/IEC 27002:2022.",
        "ISO/IEC 27002:2013 has been superseded by ISO/IEC 27002:2022.",
    ),
    (
        "OUTDATED_LAW_677_2001",
        re.compile(r"(?i)\b(?:Legea(?:\s+nr\.?)?\s*677\s*/\s*2001|Directiva\s+95/46/CE)\b"),
        "Regulamentul (UE) 2016/679 (GDPR) & Legea nr. 190/2018",
        "Legea nr. 677/2001 a fost abrogată; prelucrarea datelor personale este guvernată de GDPR și Legea nr. 190/2018.",
        "Romanian Law 677/2001 was repealed and replaced by EU GDPR (2016/679) and Law 190/2018.",
    ),
    (
        "OUTDATED_CERT_RO",
        re.compile(r"(?i)\bCERT[\-\s]?RO\b"),
        "DNSC (Directoratul Național de Securitate Cibernetică)",
        "CERT-RO a fost desființat și reorganizat în Directoratul Național de Securitate Cibernetică (DNSC — OUG nr. 104/2021).",
        "CERT-RO has been reorganized into DNSC (National Cyber Security Directorate).",
    ),
    (
        "OUTDATED_PCI_DSS_3",
        re.compile(r"(?i)\bPCI[\-\s]?DSS\s*v?3\.\d(?:\.\d)?\b"),
        "PCI DSS v4.0",
        "PCI DSS v3.2.1 a fost retras; referința trebuie actualizată la PCI DSS v4.0.",
        "PCI DSS v3.x has been retired; update references to PCI DSS v4.0.",
    ),
]


def _safe_date(year: int, month: int, day: int) -> date | None:
    if year < 1995 or year > 2045 or month < 1 or month > 12 or day < 1:
        return None
    max_day = calendar.monthrange(year, month)[1]
    if day > max_day:
        return None
    return date(year, month, day)


def _extract_first_date(raw_value: str) -> date | None:
    folded = _fold_diacritics(raw_value)

    m = _ISO_DATE_RE.search(folded)
    if m:
        return _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    m = _DMY_DATE_RE.search(folded)
    if m:
        return _safe_date(int(m.group(3)), int(m.group(2)), int(m.group(1)))

    m = _TEXT_DMY_RE.search(folded)
    if m:
        mo = _MONTH_MAP.get(m.group(2).lower())
        if mo:
            return _safe_date(int(m.group(3)), mo, int(m.group(1)))

    m = _TEXT_MDY_RE.search(folded)
    if m:
        mo = _MONTH_MAP.get(m.group(1).lower())
        if mo:
            return _safe_date(int(m.group(3)), mo, int(m.group(2)))

    return None


def _clean_field_value(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = re.sub(r"\s+", " ", raw).strip(" \t\r\n:|-")
    # Treat explicit placeholder blanks (TBD, N/A, ____) as missing
    if not cleaned or re.fullmatch(r"(?i)(?:tbd|n/?a|none|necompletat|lipsa|[-_.]{2,})", cleaned):
        return None
    return cleaned


def _normalize_classification(raw: str | None) -> str | None:
    if not raw:
        return None
    folded = _fold_diacritics(raw).lower()
    if "strict confidential" in folded or "restrict" in folded:
        return "Restricted"
    if "confidential" in folded:
        return "Confidential"
    if "intern" in folded:
        return "Internal"
    if "public" in folded:
        return "Public"
    return None


def extract_policy_metadata(
    *,
    full_text: str,
    blocks: list[ParsedBlock] | None = None,
    language: Literal["ro", "en"] = "ro",
    reference_date: date | None = None,
) -> PolicyMetadata:
    """Extract governance metadata from pages 1-2 and audit outdated references across the full document."""
    today = reference_date or date.today()
    is_ro = language == "ro"

    # Build header text slice from pages 1-2 (or first 4000 chars for plain-text inputs)
    if blocks:
        header_lines = [b.text for b in blocks if b.page_number <= 2]
        header_text = "\n".join(header_lines)
    else:
        header_text = full_text[:4000]

    folded_header = _fold_diacritics(header_text)

    doc_id_m = _DOC_ID_RE.search(folded_header)
    document_id = _clean_field_value(doc_id_m.group(1)) if doc_id_m else None

    title_m = _TITLE_LABEL_RE.search(folded_header)
    if title_m:
        title = _clean_field_value(
            header_text[title_m.start(1) : title_m.end(1)]
            if title_m.end(1) <= len(header_text)
            else title_m.group(1)
        )
    else:
        # Fallback: first non-empty line that looks like a policy title
        first_lines = [ln.strip() for ln in header_text.splitlines() if len(ln.strip()) >= 6]
        title = first_lines[0][:140] if first_lines else None

    ver_m = _VERSION_RE.search(folded_header)
    version = ver_m.group(1) if ver_m else None

    owner_m = _OWNER_RE.search(folded_header)
    owner = _clean_field_value(owner_m.group(1)) if owner_m else None

    approver_m = _APPROVER_RE.search(folded_header)
    approver = _clean_field_value(approver_m.group(1)) if approver_m else None

    eff_m = _EFFECTIVE_DATE_RE.search(folded_header)
    eff_dt = _extract_first_date(eff_m.group(1)) if eff_m else None

    last_rev_m = _LAST_REVIEW_RE.search(folded_header)
    last_rev_dt = _extract_first_date(last_rev_m.group(1)) if last_rev_m else None

    next_rev_m = _NEXT_REVIEW_RE.search(folded_header)
    next_rev_dt = _extract_first_date(next_rev_m.group(1)) if next_rev_m else None

    cls_m = _CLASSIFICATION_LABEL_RE.search(folded_header)
    classification = _normalize_classification(cls_m.group(1)) if cls_m else None
    if not classification:
        # Check standalone classification badges in first 800 chars (document cover banner)
        cover_m = _CLASSIFICATION_VALUE_RE.search(folded_header[:800])
        if cover_m:
            classification = _normalize_classification(cover_m.group(1))

    aud_m = _AUDIENCE_RE.search(folded_header)
    target_audience = _clean_field_value(aud_m.group(1)) if aud_m else None

    # Check mandatory fields
    has_review_date = bool(last_rev_dt or next_rev_dt)
    field_presence = {
        "document_id": bool(document_id),
        "version": bool(version),
        "owner": bool(owner),
        "approver": bool(approver),
        "effective_date": bool(eff_dt),
        "review_date": has_review_date,
        "classification": bool(classification),
        "target_audience": bool(target_audience),
    }
    missing_fields = [k for k, present in field_presence.items() if not present]

    # Staleness & Review cycle audit (> 12 months / overdue / missing review date)
    is_stale = False
    stale_reason: str | None = None
    twelve_months_ago = today - timedelta(days=365)

    if not has_review_date:
        is_stale = True
        if eff_dt and eff_dt < twelve_months_ago:
            stale_reason = (
                f"Lipsește data revizuirii, iar data intrării în vigoare ({eff_dt.isoformat()}) este mai veche de 12 luni."
                if is_ro
                else f"No review date specified and effective date ({eff_dt.isoformat()}) is older than 12 months."
            )
        else:
            stale_reason = (
                "Documentul nu specifică o dată a ultimei sau următoarei revizuiri (ciclu anual obligatoriu)."
                if is_ro
                else "Document does not specify a Last Reviewed or Next Review date (annual cycle required)."
            )
    elif next_rev_dt and next_rev_dt < today:
        is_stale = True
        stale_reason = (
            f"Data următoarei revizuiri ({next_rev_dt.isoformat()}) este depășită."
            if is_ro
            else f"Next Review Date ({next_rev_dt.isoformat()}) is overdue."
        )
    elif last_rev_dt and last_rev_dt < twelve_months_ago and not (next_rev_dt and next_rev_dt >= today):
        is_stale = True
        stale_reason = (
            f"Ultima revizuire ({last_rev_dt.isoformat()}) a avut loc acum mai mult de 12 luni."
            if is_ro
            else f"Last Reviewed Date ({last_rev_dt.isoformat()}) is more than 12 months old."
        )

    # Full-document scan for repealed / outdated laws & standards
    folded_full = _fold_diacritics(full_text)
    outdated_refs: list[OutdatedReference] = []
    outdated_labels: list[str] = []

    for code, pattern, replacement, exp_ro, exp_en in _OUTDATED_RULES:
        match = pattern.search(folded_full)
        if match:
            matched_str = match.group(0).strip()
            outdated_refs.append(
                OutdatedReference(
                    code=code,
                    matched_text=matched_str,
                    replacement=replacement,
                    explanation_ro=exp_ro,
                    explanation_en=exp_en,
                )
            )
            outdated_labels.append(
                f"{matched_str} (înlocuit de {replacement})"
                if is_ro
                else f"{matched_str} (replaced by {replacement})"
            )

    # Build structured hygiene findings (MISSING_METADATA + OUTDATED_REFERENCE)
    hygiene_findings: list[HygieneFinding] = []
    if missing_fields:
        critical_missing = {"owner", "approver", "review_date"} & set(missing_fields)
        hygiene_findings.append(
            HygieneFinding(
                finding_type="MISSING_METADATA",
                severity="HIGH" if critical_missing else "MEDIUM",
                issue_title=(
                    f"Antet de guvernanță incomplet ({len(missing_fields)} câmpuri lipsă)"
                    if is_ro
                    else f"Incomplete Governance Header ({len(missing_fields)} missing fields)"
                ),
                explanation=(
                    f"Câmpuri obligatorii nedetectate în antetul documentului: {', '.join(missing_fields)}."
                    if is_ro
                    else f"Mandatory governance metadata missing from document header: {', '.join(missing_fields)}."
                ),
                audit_impact=(
                    "Auditorii ISO 27001 (A.5.1) și DNSC semnalează neconformități de control al documentelor atunci când lipsesc proprietarul, aprobatorul sau ciclul de revizuire."
                    if is_ro
                    else "ISO 27001 (A.5.1) and regulatory auditors flag document-control non-conformities when owner, approver, or review schedule are absent."
                ),
                suggested_rewrite=(
                    "Adăugați un tabel de control al documentului pe pagina 1: Cod Document | Versiune | Proprietar Rol | Aprobator | Data intrării în vigoare | Următoarea revizuire (+12 luni) | Clasificare (Intern/Confidențial) | Aplicabilitate."
                    if is_ro
                    else "Add a Document Control table on Page 1: Document ID | Version | Owner Role | Approver Role | Effective Date | Next Review Date (+12 months) | Classification (Internal/Confidential) | Target Audience."
                ),
                cited_control_code="ISO27001_A5_1",
            )
        )

    if is_stale and has_review_date and stale_reason:
        hygiene_findings.append(
            HygieneFinding(
                finding_type="MISSING_METADATA",
                severity="HIGH",
                issue_title=(
                    "Document expirat / revizuire anuală depășită"
                    if is_ro
                    else "Stale Policy / Overdue Annual Review"
                ),
                explanation=stale_reason,
                audit_impact=(
                    "Politicile nerevizuite în ultimele 12 luni constituie neconformitate la auditurile ISO 27001 și NIS2."
                    if is_ro
                    else "Policies not reviewed within the last 12 months trigger findings during ISO 27001 and NIS2 audits."
                ),
                suggested_rewrite=(
                    f"Efectuați revizuirea anuală, actualizați versiunea documentului și stabiliți «Data următoarei revizuiri: {(today + timedelta(days=365)).isoformat()}»."
                    if is_ro
                    else f"Complete the annual review, increment version, and record 'Next Review Date: {(today + timedelta(days=365)).isoformat()}'."
                ),
                cited_control_code="ISO27001_A5_1",
            )
        )

    for ref in outdated_refs:
        hygiene_findings.append(
            HygieneFinding(
                finding_type="OUTDATED_REFERENCE",
                severity="HIGH",
                issue_title=(
                    f"Referință legislativă/standard abrogată: {ref.matched_text}"
                    if is_ro
                    else f"Repealed / Outdated Reference: {ref.matched_text}"
                ),
                explanation=ref.explanation_ro if is_ro else ref.explanation_en,
                audit_impact=(
                    "Citarea actelor normative abrogate invalidează alinierea juridică a politicii în fața auditorilor externi (ISO/DNSC/ITM)."
                    if is_ro
                    else "Citing repealed statutes or retired standards undermines legal alignment during external audits."
                ),
                suggested_rewrite=(
                    f"Înlocuiți toate referințele la «{ref.matched_text}» cu «{ref.replacement}» și actualizați controalele aferente."
                    if is_ro
                    else f"Replace all references to '{ref.matched_text}' with '{ref.replacement}' and align corresponding controls."
                ),
                cited_control_code="ISO27001_A5_31",
            )
        )

    # Deterministic Governance Sub-Score (0-100)
    present_count = sum(1 for v in field_presence.values() if v)
    base_score = round((present_count / len(field_presence)) * 100)
    staleness_penalty = 15 if (is_stale and has_review_date) else 0
    outdated_penalty = min(40, len(outdated_refs) * 12)
    governance_score = max(0, min(100, base_score - staleness_penalty - outdated_penalty))

    return PolicyMetadata(
        document_id=document_id,
        title=title,
        version=version,
        owner=owner,
        approver=approver,
        effective_date=eff_dt.isoformat() if eff_dt else None,
        last_reviewed_date=last_rev_dt.isoformat() if last_rev_dt else None,
        next_review_date=next_rev_dt.isoformat() if next_rev_dt else None,
        classification=classification,
        target_audience=target_audience,
        missing_fields=missing_fields,
        is_stale=is_stale,
        stale_reason=stale_reason,
        outdated_references=outdated_refs,
        outdated_reference_labels=outdated_labels,
        governance_score=governance_score,
        hygiene_findings=hygiene_findings,
    )
