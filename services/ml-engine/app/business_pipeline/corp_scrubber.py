"""Stage B2: Corporate Secret & Employee PII Scrubber.

Extends Consumer Mode's local PII scrubber with enterprise confidentiality
redaction patterns executed strictly inside the local Python service before
any external LLM call or log emission:
- RFC1918 private IPv4/CIDR & IPv6 ULA/link-local addresses -> [INTERNAL_IP]
- API keys, JWTs, PEM keys, Bearer tokens, DB connection strings, inline
  passwords/secrets -> [SECRET_REDACTED]
- Internal hostnames / AD domains (*.corp.local, *.internal, srv-*, DOMAIN\\user)
  -> [INTERNAL_HOST]
- Romanian CUI/CIF tax IDs & Trade Register numbers (Jxx/...) -> [CORP_ENTITY]
- Employee PII (CNP, IBAN, email, phone, CI/BI, contextual personal names)
  -> [EMPLOYEE_PII] (while preserving generic corporate role titles like CISO,
  DPO, HR Manager, Director General).

Raw secret/PII values are never logged or exposed via __repr__.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.pipeline.classifier import _fold_diacritics
from app.pipeline.pii_scrubber import PIIScrubber

logger = logging.getLogger("clauzaguard.business.corp_scrubber")

# 1. Database & service connection strings with embedded credentials
_CONN_STRING_RE = re.compile(
    r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|amqp|amqps|mssql|ldaps?)"
    r"://[^\s\"'<>]{6,}",
    re.IGNORECASE,
)

# 2. PEM private key blocks
_PEM_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]{10,}?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)

# 3. JWTs (3 dot-separated base64url segments starting with eyJ)
_JWT_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})(?![A-Za-z0-9_-])"
)

# 4. Known API key / access token prefixes (AWS, GitHub, OpenAI/Stripe/Anthropic, Google, Slack)
_API_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_-])("
    r"AKIA[0-9A-Z]{16}"
    r"|ASIA[0-9A-Z]{16}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|sk-(?:live-|test-|proj-|ant-)?[A-Za-z0-9_-]{16,}"
    r"|AIza[0-9A-Za-z\-_]{30,}"
    r"|xox[baprs]-[0-9A-Za-z-]{10,}"
    r")(?![A-Za-z0-9_-])"
)

# 5. HTTP Bearer tokens
_BEARER_TOKEN_RE = re.compile(
    r"(?i)(\bBearer\s+)([A-Za-z0-9._~+/=-]{16,})"
)

# 6. Inline secret assignments (preserves key label, masks value)
_INLINE_SECRET_RE = re.compile(
    r"(?i)(\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|secret[_-]?key|"
    r"client[_-]?secret|auth[_-]?token|private[_-]?key|password|passwd|parola|db_pass)\s*[:=]\s*[\"']?)"
    r"([^\s\"',;]{6,})([\"']?)"
)

# 7. RFC1918 Private IPv4 (+ optional /CIDR) and IPv6 ULA/Link-local
_PRIVATE_IPV4_RE = re.compile(
    r"(?<!\d)("
    r"10(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}"
    r"|172\.(?:1[6-9]|2\d|3[0-1])(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){2}"
    r"|192\.168(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){2}"
    r")(?:/(?:3[0-2]|[12]?\d))?(?!\d)"
)

_PRIVATE_IPV6_RE = re.compile(
    r"(?<![0-9A-Fa-f:])((?:fc|fd)[0-9a-fA-F]{2}:[0-9a-fA-F:]{2,39}|fe80:[0-9a-fA-F:]{2,39})(?:/\d{1,3})?(?![0-9A-Fa-f:])"
)

# 8. Internal hostnames, local AD FQDNs, infra server names & DOMAIN\user logins
_INTERNAL_FQDN_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])"
    r"([a-zA-Z0-9][a-zA-Z0-9-]*(?:\.[a-zA-Z0-9-]+)*\.(?:corp\.local|ad\.local|internal|intranet|corp|lan|local))"
    r"(?![A-Za-z0-9_.-])",
    re.IGNORECASE,
)

_INFRA_HOST_RE = re.compile(
    r"(?<![A-Za-z0-9_-])"
    r"((?:srv|db|ad-dc|dc|app|prod|stg|vpn|fw|k8s|sql|mail|nas)-[a-z0-9][a-z0-9-]{1,28})"
    r"(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)

_AD_DOMAIN_USER_RE = re.compile(
    r"(?<![A-Za-z0-9_\\])([A-Z][A-Z0-9_-]{1,14}\\[A-Za-z0-9._-]{2,32})(?![A-Za-z0-9_\\])"
)

# 9. Romanian corporate tax IDs (CUI / CIF / VAT RO...) and Trade Register (Jxx/...)
_RO_CUI_CONTEXTUAL_RE = re.compile(
    r"(?i)(\b(?:C\.?\s*U\.?\s*I\.?|C\.?\s*I\.?\s*F\.?|Cod\s+(?:Unic\s+de\s+Inregistrare|Fiscal))\s*[:\-]?\s*)"
    r"((?:RO\s*)?\d{2,10})\b"
)

_RO_VAT_STANDALONE_RE = re.compile(
    r"(?<![A-Za-z0-9])(RO\s?\d{6,10})(?![A-Za-z0-9])"
)

_RO_TRADE_REG_RE = re.compile(
    r"(?<![A-Za-z0-9])(J\d{1,2}/\d{1,6}/(?:19|20)\d{2})(?![A-Za-z0-9])"
)

# 10. Contextual personal employee names (only after explicit person-introducing cues)
_PERSON_CUE_RE = re.compile(
    r"(?i)(\b(?:dl\.?|dna\.?|domnul|doamna|mr\.?|ms\.?|mrs\.?|"
    r"intocmit\s+de|redactat\s+de|verificat\s+de|aprobat\s+de|elaborat\s+de|"
    r"persoana\s+de\s+contact|contact\s+person|prepared\s+by|authored\s+by|"
    r"reviewed\s+by|approved\s+by|signed\s+by|employee|salariatul|angajatul)"
    r"\s*[:\-]?\s*)"
    r"([A-ZĂÂÎȘŞȚŢ][a-zăâîșşțţ]{1,20}(?:[\s-]+[A-ZĂÂÎȘŞȚŢ][a-zăâîșşțţ]{1,20}){1,2})\b"
)

# Generic corporate role / department nouns that must NOT be mistaken for employee names
_ROLE_TITLE_WORDS = {
    "director",
    "general",
    "manager",
    "officer",
    "chief",
    "head",
    "lead",
    "admin",
    "administrator",
    "responsabil",
    "echipa",
    "departament",
    "departamentul",
    "consiliul",
    "consiliului",
    "administratie",
    "conducere",
    "conducerea",
    "comisia",
    "comitetul",
    "securitate",
    "security",
    "information",
    "compliance",
    "audit",
    "intern",
    "internal",
    "legal",
    "juridic",
    "resurse",
    "umane",
    "human",
    "resources",
    "data",
    "protection",
    "privacy",
    "operations",
    "operational",
    "technical",
    "tehnic",
    "system",
    "owner",
    "proprietar",
    "service",
    "desk",
    "helpdesk",
    "support",
    "board",
    "executive",
    "management",
    "president",
    "presedinte",
    "administratorul",
    "societatii",
    "companiei",
    "calitate",
    "quality",
    "risk",
    "risc",
    "ciso",
    "dpo",
    "cto",
    "ceo",
    "cfo",
    "cio",
    "nis",
}


def _looks_like_role_title(candidate: str) -> bool:
    tokens = [
        _fold_diacritics(tok).lower()
        for tok in re.split(r"[\s-]+", candidate.strip())
        if tok.strip()
    ]
    if not tokens:
        return True
    return any(tok in _ROLE_TITLE_WORDS for tok in tokens)


@dataclass(slots=True)
class CorpRedactedOccurrence:
    """Volatile in-memory record of a single redacted corporate secret or PII token."""

    category: str
    placeholder: str
    _original_value: str = field(repr=False)

    def __repr__(self) -> str:
        return (
            f"CorpRedactedOccurrence(category={self.category!r}, "
            f"placeholder={self.placeholder!r})"
        )


@dataclass
class CorpScrubResult:
    """Log-safe corporate redaction result (raw values are never printed or logged)."""

    redacted_text: str
    redacted_count: int
    counts_by_category: dict[str, int]
    _occurrences: list[CorpRedactedOccurrence] = field(default_factory=list, repr=False)

    def summary(self) -> dict[str, int]:
        return dict(self.counts_by_category)


class CorporateScrubber:
    """Local corporate secret, infrastructure, entity, and employee PII redactor."""

    def __init__(self) -> None:
        self._pii_scrubber = PIIScrubber(strict_iban_checksum=False)

    def scrub_text(self, text: str) -> CorpScrubResult:
        if not text:
            return CorpScrubResult(
                redacted_text="",
                redacted_count=0,
                counts_by_category={},
                _occurrences=[],
            )

        counts: dict[str, int] = {}
        occurrences: list[CorpRedactedOccurrence] = []

        def _record(category: str, placeholder: str, raw_value: str) -> str:
            counts[category] = counts.get(category, 0) + 1
            occurrences.append(
                CorpRedactedOccurrence(
                    category=category,
                    placeholder=placeholder,
                    _original_value=raw_value,
                )
            )
            return placeholder

        redacted = text

        # 1. Secrets & credentials first (longest structured patterns)
        redacted = _PEM_KEY_RE.sub(
            lambda m: _record("SECRET", "[SECRET_REDACTED]", m.group(0)), redacted
        )
        redacted = _CONN_STRING_RE.sub(
            lambda m: _record("SECRET", "[SECRET_REDACTED]", m.group(0)), redacted
        )
        redacted = _JWT_RE.sub(
            lambda m: _record("SECRET", "[SECRET_REDACTED]", m.group(1)), redacted
        )
        redacted = _API_TOKEN_RE.sub(
            lambda m: _record("SECRET", "[SECRET_REDACTED]", m.group(1)), redacted
        )
        redacted = _BEARER_TOKEN_RE.sub(
            lambda m: f"{m.group(1)}{_record('SECRET', '[SECRET_REDACTED]', m.group(2))}",
            redacted,
        )

        def _replace_inline_secret(m: re.Match[str]) -> str:
            val = m.group(2)
            # Avoid redacting placeholders or prose words like "minimum", "obligatoriu"
            if val.startswith("[") and val.endswith("]"):
                return m.group(0)
            return f"{m.group(1)}{_record('SECRET', '[SECRET_REDACTED]', val)}{m.group(3)}"

        redacted = _INLINE_SECRET_RE.sub(_replace_inline_secret, redacted)

        # 2. Internal private IPs (RFC1918 IPv4 + IPv6 ULA/link-local)
        redacted = _PRIVATE_IPV4_RE.sub(
            lambda m: _record("INTERNAL_IP", "[INTERNAL_IP]", m.group(0)), redacted
        )
        redacted = _PRIVATE_IPV6_RE.sub(
            lambda m: _record("INTERNAL_IP", "[INTERNAL_IP]", m.group(0)), redacted
        )

        # 3. Internal hostnames & Active Directory logins
        redacted = _INTERNAL_FQDN_RE.sub(
            lambda m: _record("INTERNAL_HOST", "[INTERNAL_HOST]", m.group(1)), redacted
        )
        redacted = _INFRA_HOST_RE.sub(
            lambda m: _record("INTERNAL_HOST", "[INTERNAL_HOST]", m.group(1)), redacted
        )
        redacted = _AD_DOMAIN_USER_RE.sub(
            lambda m: _record("INTERNAL_HOST", "[INTERNAL_HOST]", m.group(1)), redacted
        )

        # 4. Consumer PII primitives (IBAN, Email, CNP, Phone, CI/BI) -> normalized to [EMPLOYEE_PII]
        # Run before standalone RO VAT regex so 24-char RO IBANs are never half-matched as VAT IDs
        pii_res = self._pii_scrubber.scrub_text(redacted)
        redacted = pii_res.redacted_text
        if pii_res.redacted_count > 0:
            for pii_placeholder in (
                "[CNP_REDACTED]",
                "[EMAIL_REDACTED]",
                "[PHONE_REDACTED]",
                "[ID_REDACTED]",
                "[IBAN_REDACTED]",
            ):
                redacted = redacted.replace(pii_placeholder, "[EMPLOYEE_PII]")
            counts["EMPLOYEE_PII"] = counts.get("EMPLOYEE_PII", 0) + pii_res.redacted_count

        # 5. Romanian Corporate Entities (CUI / CIF / VAT / Trade Register)
        redacted = _RO_CUI_CONTEXTUAL_RE.sub(
            lambda m: f"{m.group(1)}{_record('CORP_ENTITY', '[CORP_ENTITY]', m.group(2))}",
            redacted,
        )
        redacted = _RO_VAT_STANDALONE_RE.sub(
            lambda m: _record("CORP_ENTITY", "[CORP_ENTITY]", m.group(1)), redacted
        )
        redacted = _RO_TRADE_REG_RE.sub(
            lambda m: _record("CORP_ENTITY", "[CORP_ENTITY]", m.group(1)), redacted
        )

        # 6. Contextual employee personal names (skipping generic corporate role titles)
        def _replace_person_name(m: re.Match[str]) -> str:
            prefix = m.group(1)
            candidate = m.group(2)
            if _looks_like_role_title(candidate):
                return m.group(0)
            return f"{prefix}{_record('EMPLOYEE_PII', '[EMPLOYEE_PII]', candidate)}"

        redacted = _PERSON_CUE_RE.sub(_replace_person_name, redacted)

        total = sum(counts.values())
        if total > 0:
            # Strict privacy rule: log aggregate counts ONLY, never raw values
            logger.info("Corporate scrubber redacted %d tokens locally: %s", total, counts)

        return CorpScrubResult(
            redacted_text=redacted,
            redacted_count=total,
            counts_by_category=counts,
            _occurrences=occurrences,
        )

    def scrub_batch(self, texts: list[str]) -> tuple[list[str], int, dict[str, int]]:
        """Scrub a batch of statement strings, returning redacted texts and aggregate counts."""
        redacted_texts: list[str] = []
        total_count = 0
        agg_counts: dict[str, int] = {}

        for text in texts:
            res = self.scrub_text(text)
            redacted_texts.append(res.redacted_text)
            total_count += res.redacted_count
            for cat, n in res.counts_by_category.items():
                agg_counts[cat] = agg_counts.get(cat, 0) + n

        return redacted_texts, total_count, agg_counts


corporate_scrubber = CorporateScrubber()
