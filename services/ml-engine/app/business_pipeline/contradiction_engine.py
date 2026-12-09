"""Stage B5: Intra-Document & Cross-Document Contradiction Engine (NLI + Vector Clustering).

Detects conflicting operational, numeric, frequency, and polarity rules both
within a single policy (`is_cross_document=False`) and across the entire
CorporateWorkspace policy library (`is_cross_document=True`):
1. Candidate Pair Generation: compares normative statements (`OBLIGATION`,
   `PROCEDURE_STEP`, `ROLE_RESPONSIBILITY`) using cached 1024-d `BAAI/bge-m3`
   cosine similarity (`0.62 <= sim <= 0.94`) or shared operational topics.
2. NLI Cross-Encoder Filtering: scores candidate pairs locally using
   `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` when `ENABLE_LOCAL_NLI=true` (with
   a clean Section 10 graceful fallback on CPU/low-VRAM/offline machines),
   augmented by bilingual RO+EN numeric/cadence/polarity conflict analysis and
   a scope-differentiation guard (so Standard Users vs. Privileged Admins rules
   are never falsely flagged). Retains pairs with `nli_score > 0.72`.
3. Grounded LLM Contradiction Verification: verifies top-K pairs (max 15/doc)
   via structured JSON LLM output (with deterministic offline fallback) to
   eliminate false positives and generate reconciliation guidance.
"""

from __future__ import annotations

import asyncio
import logging
import re
import threading
from typing import Any, Literal

import psycopg
from pydantic import BaseModel, Field

from app.business_pipeline.gap_mapper import _cosine_sim, _parse_pgvector_text
from app.business_pipeline.policy_classifier import (
    PolicyStatementItem,
    PolicyStatementPrediction,
)
from app.business_pipeline.policy_synthesizer import (
    compute_consistency_sub_score,
    policy_synthesizer,
)
from app.core.config import settings
from app.pipeline.classifier import _fold_diacritics
from app.pipeline.rag_retriever import BgeM3Embedder

logger = logging.getLogger("clauzaguard.business.contradiction_engine")

SeverityLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]

NORMATIVE_STATEMENT_TYPES = {
    "OBLIGATION",
    "PROCEDURE_STEP",
    "ROLE_RESPONSIBILITY",
}


class WorkspaceStatementRecord(BaseModel):
    """Existing PolicyStatement loaded from another policy in the same CorporateWorkspace."""

    policy_id: str
    policy_title: str
    statement_index: int
    section_heading: str | None = None
    statement_type: str
    text: str
    embedding: list[float] = Field(default_factory=list, exclude=True)


class CandidateConflictPair(BaseModel):
    is_cross_document: bool
    source_statement_index: int
    source_section: str | None = None
    source_excerpt: str
    target_policy_id: str | None = None
    target_policy_title: str | None = None
    target_statement_index: int
    target_section: str | None = None
    target_excerpt: str
    cosine_similarity: float
    shared_topics: list[str] = Field(default_factory=list)
    nli_score: float = 0.0
    cue_detail_ro: str | None = None
    cue_detail_en: str | None = None
    is_scope_exception: bool = False


class ConfirmedContradiction(BaseModel):
    """Confirmed intra-document or cross-document contradiction (Section 6.1 shape)."""

    is_cross_document: bool
    target_policy_id: str | None = None
    target_policy_title: str | None = None
    source_section: str | None = None
    source_excerpt: str
    target_section: str | None = None
    target_excerpt: str
    nli_score: float = Field(ge=0.0, le=1.0)
    severity: SeverityLevel
    conflict_summary: str
    recommended_fix: str
    verification_backend: str = "hybrid_vector+grounded"


class ContradictionEngineResult(BaseModel):
    contradictions: list[ConfirmedContradiction] = Field(default_factory=list)
    candidate_pairs_evaluated: int = 0
    consistency_sub_score: int = Field(default=100, ge=0, le=100)
    nli_backend_used: str = "hybrid_numeric_fallback"


# --- Operational Domain Topics (RO + EN, diacritic-folded) ---

_TOPIC_PATTERNS: dict[str, re.Pattern[str]] = {
    "backup_restore": re.compile(
        r"\b(?:backup|copii(?:le)?\s+de\s+rezerva|restaurar|restore|recovery\s+test|dr\s+test)\b"
    ),
    "password_expiry": re.compile(
        r"\b(?:parol[ae]|parolele|password(?:s)?|passphrase|schimbarea\s+parolei|credential)\b"
    ),
    "access_review": re.compile(
        r"\b(?:revizuir(?:e|ea)\s+(?:dreptur|contur|acces)|access\s+reviews?|recertific|drepturi(?:le|lor)?\s+de\s+acces|conturi(?:le|lor)?\s+(?:privilegiate|de\s+acces|utilizator))\b"
    ),
    "incident_reporting": re.compile(
        r"\b(?:incident|dnsc|anspdcp|bresa|breach|notificare\s+(?:incident|bresa)|early\s+warning|avertizare\s+timpurie)\b"
    ),
    "log_retention": re.compile(
        r"\b(?:log(?:s|uri)?|jurnal(?:e|izare)?|siem|audit\s+logs?|retenti(?:e|a)\s+(?:log|jurnal))\b"
    ),
    "data_retention": re.compile(
        r"\b(?:retenti(?:e|a)\s+datelor|stocare(?:a)?\s+datelor|data\s+retention|cctv|inregistrari(?:le)?\s+video|stergere(?:a)?\s+datelor)\b"
    ),
    "mfa_auth": re.compile(
        r"\b(?:mfa|2fa|multi[\-\s]?factor|doi\s+factori|autentificare\s+(?:cu\s+mai\s+multi|securizata))\b"
    ),
    "patching_vuln": re.compile(
        r"\b(?:patch(?:ing|uri)?|vulnerabilitat|actualizari(?:le)?\s+de\s+securitate|remediere\s+vulnerabilitati)\b"
    ),
    "offboarding_revocation": re.compile(
        r"\b(?:offboarding|incetare(?:a)?\s+(?:contractului|colaborarii)|plecare(?:a)?\s+angajat|revocare(?:a)?\s+(?:acces|cont)|termination)\b"
    ),
    "remote_byod": re.compile(
        r"\b(?:byod|dispozitive(?:le)?\s+personale|personal\s+devices?|telemunca|remote\s+work|vpn)\b"
    ),
    "encryption": re.compile(
        r"\b(?:criptar(?:e|ea)|encrypt(?:ed|ion)|tls|aes|chei(?:le)?\s+criptografice|bitlocker)\b"
    ),
    "policy_review": re.compile(
        r"\b(?:revizuir(?:e|ea)\s+politic|policy\s+review|actualizare(?:a)?\s+politic)\b"
    ),
    "disciplinary": re.compile(
        r"\b(?:sanctiune\s+disciplinara|cercetare\s+disciplinara|amenda\s+disciplinara|disciplinary|preaviz)\b"
    ),
}

# --- Mutually Exclusive Scope Guard (Section 4 Stage B5) ---

_SCOPE_GROUPS: list[tuple[str, re.Pattern[str], re.Pattern[str]]] = [
    (
        "account_tier",
        re.compile(
            r"\b(?:conturi(?:le)?\s+privilegiate|administratori(?:i)?|privileged\s+(?:accounts?|access|users?)|admin(?:istrator)?\s+accounts?|root\s+accounts?)\b"
        ),
        re.compile(
            r"\b(?:conturi(?:le)?\s+standard|utilizatori(?:i)?\s+standard|standard\s+(?:accounts?|users?)|regular\s+(?:accounts?|users?|employees?)|non[\-\s]?privileged)\b"
        ),
    ),
    (
        "environment_tier",
        re.compile(r"\b(?:producti[ae]|production\s+(?:systems?|servers?|env))\b"),
        re.compile(r"\b(?:dezvoltare|testare|staging|development\s+(?:systems?|servers?|env)|non[\-\s]?production)\b"),
    ),
    (
        "role_tier",
        re.compile(r"\b(?:functii(?:le)?\s+de\s+conducere|management\s+roles?|executive\s+staff)\b"),
        re.compile(r"\b(?:functii(?:le)?\s+de\s+executie|non[\-\s]?management\s+staff)\b"),
    ),
    (
        "severity_tier",
        re.compile(
            r"\b(?:critical\s+(?:vulnerabilit|incidents?|bugs?|systems?|cvss)|high[\-\s]?severity|sev[\-\s]?1|p1\s+incidents?|vulnerabilitati(?:le)?\s+critice|incidente(?:le)?\s+critice)\b"
        ),
        re.compile(
            r"\b(?:low[\-\s]?severity|low[\-\s]?risk|minor\s+(?:vulnerabilit|incidents?)|sev[\-\s]?[34]|p[34]\s+incidents?|vulnerabilitati(?:le)?\s+(?:minore|scazute))\b"
        ),
    ),
]

# --- Cadence / Numeric Value Extractors (canonicalized to days) ---

_NEVER_EXPIRE_RE = re.compile(
    r"\b(?:nu\s+expira|fara\s+expirare|nu\s+se\s+schimba\s+periodic|"
    r"do\s+not\s+expire|does\s+not\s+expire|never\s+expire[s]?|no\s+periodic\s+expiration|no\s+expiry)\b"
)

_NAMED_CADENCE_PATTERNS: list[tuple[str, float, re.Pattern[str]]] = [
    ("daily / zilnic", 1.0, re.compile(r"\b(?:zilnic|in\s+fiecare\s+zi|daily|every\s+day)\b")),
    ("weekly / săptămânal", 7.0, re.compile(r"\b(?:saptamanal|o\s+data\s+pe\s+saptamana|weekly|every\s+week)\b")),
    ("monthly / lunar", 30.0, re.compile(r"\b(?:lunar|o\s+data\s+pe\s+luna|in\s+fiecare\s+luna|monthly|every\s+month|once\s+a\s+month)\b")),
    ("quarterly / trimestrial", 90.0, re.compile(r"\b(?:trimestrial|o\s+data\s+pe\s+trimestru|quarterly|every\s+quarter|every\s+3\s+months|la\s+3\s+luni)\b")),
    ("semi-annually / semestrial", 180.0, re.compile(r"\b(?:semestrial|de\s+doua\s+ori\s+pe\s+an|semi[\-\s]?annually|every\s+6\s+months|la\s+6\s+luni)\b")),
    ("annually / anual", 365.0, re.compile(r"\b(?:anual|o\s+data\s+pe\s+an|annually|yearly|once\s+a\s+year|every\s+year|every\s+12\s+months|la\s+12\s+luni)\b")),
]

_NUMERIC_TIME_RE = re.compile(
    r"\b(\d{1,4})\s*(?:de\s+)?(ore|ora|hours?|h|zile(?:\s+lucratoare|\s+calendaristice)?|days?|saptamani|weeks?|luni|months?|ani|years?)\b"
)

_PROHIBITION_RE = re.compile(
    r"\b(?:este\s+interzis[ae]?|se\s+interzice|interzis[ae]?|nu\s+este\s+permis[ae]?|nu\s+au\s+voie|"
    r"strictly\s+prohibited|prohibited|forbidden|not\s+permitted|not\s+allowed|must\s+not|shall\s+not|banned)\b"
)
_PERMISSION_RE = re.compile(
    r"\b(?:este\s+permis[ae]?|sunt\s+permise|se\s+permite|au\s+voie|"
    r"is\s+permitted|are\s+permitted|is\s+allowed|are\s+allowed|may\s+use|allowed\s+to|permitted\s+to)\b"
)
_MANDATORY_RE = re.compile(
    r"\b(?:este\s+obligatori[ue]|sunt\s+obligatorii|strict\s+obligatori[ue]|obligatoriu|"
    r"strictly\s+mandatory|is\s+mandatory|are\s+mandatory|mandatory\s+for|strictly\s+required|must\s+enforce)\b"
)
_OPTIONAL_RE = re.compile(
    r"\b(?:este\s+optional[ae]?|optional[ae]?|facultativ[ae]?|nu\s+este\s+obligatori[ue]|"
    r"is\s+optional|are\s+optional|optional\s+for|not\s+mandatory|not\s+required|voluntary)\b"
)


def _extract_topics(folded: str) -> set[str]:
    return {name for name, rx in _TOPIC_PATTERNS.items() if rx.search(folded)}


def _is_legitimate_scope_differentiation(folded_a: str, folded_b: str) -> bool:
    """Return True if A and B govern mutually exclusive scopes (e.g., Privileged vs Standard accounts)."""
    for _group_name, rx_high, rx_low in _SCOPE_GROUPS:
        a_high, a_low = bool(rx_high.search(folded_a)), bool(rx_low.search(folded_a))
        b_high, b_low = bool(rx_high.search(folded_b)), bool(rx_low.search(folded_b))
        # A strictly describes tier 1 while B strictly describes tier 2 (or vice versa)
        if (a_high and not a_low and b_low and not b_high) or (
            b_high and not b_low and a_low and not a_high
        ):
            return True
    return False


_RETENTION_CONTEXT_RE = re.compile(
    r"(?:retain(?:ed)?|archiv(?:ed|area)?|stor(?:ed|age)|kept|pastrat[ae]?|arhivat[ae]?|stocat[ae]?|"
    r"retenti[ae]|for\s+at\s+least|timp\s+de|pe\s+o\s+perioada\s+de)\s*[^.]{0,30}$"
)
_CADENCE_PREFIX_RE = re.compile(
    r"(?:every|once\s+every|la\s+fiecare|o\s+data\s+la|expire[s]?\s+every)\s+$"
)


def _extract_time_values(folded: str) -> list[tuple[str, str, float]]:
    """Extract normalized time tuples (kind, label, canonical_days).

    Kinds:
    - NEVER: explicit non-expiration (-1.0)
    - CADENCE: recurring execution frequency (monthly, quarterly, annually, every 90 days)
    - RETENTION: archive / log / data storage retention period (e.g. archived for 12 months)
    - SLA_DURATION: concrete deadline or expiry duration (e.g. within 24 hours, 90 days)
    """
    values: list[tuple[str, str, float]] = []
    if _NEVER_EXPIRE_RE.search(folded):
        values.append(("NEVER", "never expires / nu expiră", -1.0))

    for label, days, rx in _NAMED_CADENCE_PATTERNS:
        if rx.search(folded):
            values.append(("CADENCE", label, days))

    for m in _NUMERIC_TIME_RE.finditer(folded):
        qty = float(m.group(1))
        unit = m.group(2).lower()
        if qty <= 0:
            continue
        if unit.startswith(("or", "hour")) or unit == "h":
            days = qty / 24.0
        elif unit.startswith(("zil", "day")):
            days = qty
        elif unit.startswith(("sapt", "week")):
            days = qty * 7.0
        elif unit.startswith(("lun", "month")):
            days = qty * 30.0
        else:
            days = qty * 365.0

        ctx_before = folded[max(0, m.start() - 48) : m.start()]
        if _RETENTION_CONTEXT_RE.search(ctx_before):
            kind = "RETENTION"
        elif _CADENCE_PREFIX_RE.search(ctx_before):
            kind = "CADENCE"
        else:
            kind = "SLA_DURATION"
        values.append((kind, f"{int(qty)} {m.group(2)}", days))

    return values


def _compare_bucket_divergence(
    bucket_a: list[tuple[str, float]],
    bucket_b: list[tuple[str, float]],
) -> tuple[float, str, str] | None:
    if not bucket_a or not bucket_b:
        return None
    min_ratio = min(
        max(va, vb) / max(1e-6, min(va, vb))
        for _, va in bucket_a
        for _, vb in bucket_b
    )
    if min_ratio >= 1.8:
        return (min_ratio, bucket_a[0][0], bucket_b[0][0])
    return None


def _analyze_deterministic_conflict(
    folded_a: str,
    folded_b: str,
    shared_topics: set[str],
) -> tuple[float, str | None, str | None]:
    """Score explicit numeric, cadence, expiry, and polarity contradictions on shared topics."""
    if not shared_topics:
        return 0.0, None, None

    vals_a = _extract_time_values(folded_a)
    vals_b = _extract_time_values(folded_b)

    # 1. Never-expire vs explicit expiry cadence/duration (excluding log retention)
    a_never = any(k == "NEVER" for k, _, _ in vals_a)
    b_never = any(k == "NEVER" for k, _, _ in vals_b)
    a_exec = [(lbl, v) for k, lbl, v in vals_a if k in {"CADENCE", "SLA_DURATION"}]
    b_exec = [(lbl, v) for k, lbl, v in vals_b if k in {"CADENCE", "SLA_DURATION"}]

    if (a_never and b_exec) or (b_never and a_exec):
        pos_lbl = b_exec[0][0] if a_never else a_exec[0][0]
        return (
            0.93,
            f"Regulă contradictorie privind expirarea: o prevedere impune «{pos_lbl}», iar cealaltă prevede că nu expiră.",
            f"Direct expiry contradiction: one rule mandates '{pos_lbl}' while the other states it does not expire.",
        )

    # 2. Execution cadence vs execution cadence (prevents log-retention durations from masking cadence conflicts!)
    a_cad = [(lbl, v) for k, lbl, v in vals_a if k == "CADENCE"]
    b_cad = [(lbl, v) for k, lbl, v in vals_b if k == "CADENCE"]
    cad_div = _compare_bucket_divergence(a_cad, b_cad) or _compare_bucket_divergence(a_exec, b_exec)
    if cad_div:
        ratio, lbl_a, lbl_b = cad_div
        return (
            0.91 if ratio >= 2.5 else 0.84,
            f"Frecvență sau termen SLA contradictoriu pentru același control ({lbl_a} vs. {lbl_b}).",
            f"Conflicting frequency or SLA timeframe for the same control ({lbl_a} vs. {lbl_b}).",
        )

    # 3. Retention duration vs retention duration
    a_ret = [(lbl, v) for k, lbl, v in vals_a if k == "RETENTION"]
    b_ret = [(lbl, v) for k, lbl, v in vals_b if k == "RETENTION"]
    ret_div = _compare_bucket_divergence(a_ret, b_ret)
    if ret_div:
        ratio, lbl_a, lbl_b = ret_div
        return (
            0.89 if ratio >= 2.5 else 0.82,
            f"Durată de retenție/arhivare contradictorie ({lbl_a} vs. {lbl_b}).",
            f"Conflicting retention/archival duration ({lbl_a} vs. {lbl_b}).",
        )

    # 4. Direct prohibition vs permission polarity on the same topic
    a_prohib = bool(_PROHIBITION_RE.search(folded_a))
    b_prohib = bool(_PROHIBITION_RE.search(folded_b))
    a_perm = bool(_PERMISSION_RE.search(folded_a)) and not a_prohib
    b_perm = bool(_PERMISSION_RE.search(folded_b)) and not b_prohib

    if (a_prohib and b_perm) or (b_prohib and a_perm):
        return (
            0.88,
            "Polaritate normativă contradictorie: o prevedere interzice explicit practica pe care cealaltă o permite.",
            "Direct normative polarity conflict: one provision prohibits what the other explicitly permits.",
        )

    # 5. Mandatory vs optional polarity on the same topic
    a_opt = bool(_OPTIONAL_RE.search(folded_a))
    b_opt = bool(_OPTIONAL_RE.search(folded_b))
    a_mand = bool(_MANDATORY_RE.search(folded_a)) and not a_opt
    b_mand = bool(_MANDATORY_RE.search(folded_b)) and not b_opt

    if (a_mand and b_opt) or (b_mand and a_opt):
        return (
            0.89,
            "Polaritate obligatoriu vs. opțional contradictorie: un control este impus ca obligatoriu într-o secțiune și opțional în alta.",
            "Direct mandatory vs. optional conflict: a control is required as mandatory in one rule and optional in another.",
        )

    return 0.0, None, None


class LocalNliScorer:
    """Lazy singleton loader for `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` with
    graceful compute fallback when `ENABLE_LOCAL_NLI=false` or unavailable.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempted = False
        self._tokenizer: Any = None
        self._model: Any = None
        self._contra_idx: int = 2
        self._backend: str = "hybrid_numeric_fallback"

    @property
    def backend_name(self) -> str:
        self._ensure_loaded()
        return self._backend

    def _ensure_loaded(self) -> None:
        if not settings.enable_local_nli:
            self._backend = "hybrid_numeric_fallback"
            return
        if self._attempted:
            return
        with self._lock:
            if self._attempted:
                return
            self._attempted = True
            try:
                from transformers import (
                    AutoModelForSequenceClassification,
                    AutoTokenizer,
                )

                model_name = settings.nli_model_name
                logger.info("Loading local NLI Cross-Encoder '%s'...", model_name)
                tokenizer = AutoTokenizer.from_pretrained(model_name, use_fast=True)
                model = AutoModelForSequenceClassification.from_pretrained(model_name)
                model.eval()

                contra_idx = 2
                id2label = getattr(model.config, "id2label", {}) or {}
                for idx, lbl in id2label.items():
                    if "contradict" in str(lbl).lower():
                        contra_idx = int(idx)
                        break

                self._tokenizer = tokenizer
                self._model = model
                self._contra_idx = contra_idx
                self._backend = f"mdeberta_nli:{model_name}"
                logger.info(
                    "Local NLI Cross-Encoder loaded successfully (contradiction label idx=%d).",
                    contra_idx,
                )
            except (OSError, RuntimeError, ValueError, ImportError) as exc:
                logger.warning(
                    "Local NLI Cross-Encoder unavailable (%s); using graceful vector + numeric/polarity fallback.",
                    exc,
                )
                self._tokenizer = None
                self._model = None
                self._backend = "hybrid_numeric_fallback"

    def score_contradiction_batch(self, pairs: list[tuple[str, str]]) -> list[float] | None:
        """Compute bidirectional max P(contradiction) for a batch of statement pairs."""
        if not settings.enable_local_nli or not pairs:
            return None
        self._ensure_loaded()
        if self._model is None or self._tokenizer is None:
            return None

        import torch

        scores: list[float] = []
        with torch.no_grad():
            for text_a, text_b in pairs:
                inputs = self._tokenizer(
                    [text_a, text_b],
                    [text_b, text_a],
                    padding=True,
                    truncation=True,
                    max_length=256,
                    return_tensors="pt",
                )
                logits = self._model(**inputs).logits
                probs = torch.softmax(logits, dim=-1)[:, self._contra_idx]
                scores.append(round(float(probs.max().item()), 4))
        return scores


local_nli_scorer = LocalNliScorer()


def load_workspace_statements(
    workspace_id: str,
    *,
    exclude_policy_id: str | None = None,
) -> list[WorkspaceStatementRecord]:
    """Fetch existing normative PolicyStatements and embeddings from other active policies in the workspace."""
    if not workspace_id or not workspace_id.strip():
        return []

    sql = """
        SELECT
            ps."policyId",
            pd.title,
            ps."statementIndex",
            ps."sectionHeading",
            ps."statementType",
            ps.text,
            ps.embedding::text
        FROM "PolicyStatement" ps
        INNER JOIN "PolicyDocument" pd ON pd.id = ps."policyId"
        WHERE pd."workspaceId" = %s
          AND ps."statementType" = ANY(%s)
          AND (%s::text IS NULL OR ps."policyId" <> %s::text)
          AND pd.status <> 'FAILED'::"ScanStatus"
          AND NOT EXISTS (
              SELECT 1
              FROM "PolicyDocument" child
              WHERE child."parentPolicyId" = pd.id
                AND child.status <> 'FAILED'::"ScanStatus"
          )
        ORDER BY pd."createdAt" DESC, ps."statementIndex" ASC
        LIMIT 800;
    """
    records: list[WorkspaceStatementRecord] = []
    try:
        with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    workspace_id.strip(),
                    list(NORMATIVE_STATEMENT_TYPES),
                    exclude_policy_id,
                    exclude_policy_id,
                ),
            )
            for row in cur.fetchall():
                records.append(
                    WorkspaceStatementRecord(
                        policy_id=row[0],
                        policy_title=row[1],
                        statement_index=row[2],
                        section_heading=row[3],
                        statement_type=row[4],
                        text=row[5],
                        embedding=_parse_pgvector_text(row[6]),
                    )
                )
    except psycopg.Error as exc:
        logger.warning("Could not load workspace statements for contradiction check: %s", exc)
    return records


_CONTRADICTION_VERIFY_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "is_genuine_conflict": {"type": "BOOLEAN"},
        "severity": {"type": "STRING", "enum": ["CRITICAL", "HIGH", "MEDIUM", "LOW"]},
        "conflict_summary": {"type": "STRING"},
        "recommended_fix": {"type": "STRING"},
    },
    "required": [
        "is_genuine_conflict",
        "severity",
        "conflict_summary",
        "recommended_fix",
    ],
}


def _offline_verify_contradiction(
    pair: CandidateConflictPair,
    *,
    language: Literal["ro", "en"],
) -> ConfirmedContradiction | None:
    if pair.is_scope_exception:
        return None
    if pair.nli_score <= settings.nli_contradiction_threshold:
        return None

    is_ro = language == "ro"
    high_impact_topics = {
        "backup_restore",
        "incident_reporting",
        "password_expiry",
        "access_review",
        "offboarding_revocation",
        "mfa_auth",
        "disciplinary",
    }
    severity: SeverityLevel = (
        "CRITICAL"
        if pair.nli_score >= 0.92 and (set(pair.shared_topics) & {"incident_reporting", "disciplinary"})
        else "HIGH"
        if pair.nli_score >= 0.84 or bool(set(pair.shared_topics) & high_impact_topics)
        else "MEDIUM"
    )

    if is_ro:
        summary = pair.cue_detail_ro or (
            f"Contradicție detectată între «{pair.source_section or 'Secțiunea sursă'}» și "
            f"«{pair.target_policy_title or pair.target_section or 'Secțiunea țintă'}» "
            "privind reguli operaționale incompatibile."
        )
        target_label = (
            f"documentul «{pair.target_policy_title}»"
            if pair.is_cross_document and pair.target_policy_title
            else f"secțiunea «{pair.target_section or 'țintă'}»"
        )
        recommended_fix = (
            f"Aliniați prevederea din «{pair.source_section or 'documentul curent'}» cu {target_label}, "
            "adoptând standardul mai strict (sau delimitând explicit excepțiile pe roluri/sisteme)."
        )
    else:
        summary = pair.cue_detail_en or (
            f"Conflicting corporate rules detected between '{pair.source_section or 'Source section'}' and "
            f"'{pair.target_policy_title or pair.target_section or 'Target section'}'."
        )
        target_label = (
            f"'{pair.target_policy_title}'"
            if pair.is_cross_document and pair.target_policy_title
            else f"section '{pair.target_section or 'target'}'"
        )
        recommended_fix = (
            f"Reconcile '{pair.source_section or 'current policy'}' with {target_label} by adopting "
            "the stricter compliant cadence/control (or explicitly documenting distinct scope tiers)."
        )

    return ConfirmedContradiction(
        is_cross_document=pair.is_cross_document,
        target_policy_id=pair.target_policy_id,
        target_policy_title=pair.target_policy_title,
        source_section=pair.source_section,
        source_excerpt=pair.source_excerpt,
        target_section=pair.target_section,
        target_excerpt=pair.target_excerpt,
        nli_score=round(pair.nli_score, 4),
        severity=severity,
        conflict_summary=summary,
        recommended_fix=recommended_fix,
        verification_backend="hybrid_vector+grounded",
    )


async def _verify_contradiction_pair(
    pair: CandidateConflictPair,
    *,
    language: Literal["ro", "en"],
    nli_backend: str,
) -> ConfirmedContradiction | None:
    if pair.is_scope_exception:
        return None

    offline = _offline_verify_contradiction(pair, language=language)
    if policy_synthesizer.active_provider() == "offline_grounded":
        if offline:
            offline.verification_backend = (
                "mdeberta_nli+grounded"
                if nli_backend.startswith("mdeberta_nli")
                else "hybrid_vector+grounded"
            )
        return offline

    lang_name = "Romanian" if language == "ro" else "English"
    prompt = (
        f"You are a senior GRC auditor verifying whether two corporate policy statements genuinely contradict each other. "
        f"Respond ONLY in {lang_name} JSON.\n"
        f"IMPORTANT: Return is_genuine_conflict=false if the statements legitimately govern different scopes "
        f"(e.g., Privileged Admins vs. Standard Users, or Production vs. Dev environments) or are complementary.\n"
        f"Return is_genuine_conflict=true ONLY if there is a real operational, numeric, cadence, or polarity contradiction.\n\n"
        f"Statement A ({pair.source_section or 'Current Policy'}): {pair.source_excerpt}\n"
        f"Statement B ({pair.target_policy_title or pair.target_section or 'Other Section'}): {pair.target_excerpt}\n"
        f"NLI Contradiction Score: {pair.nli_score:.2f}"
    )
    raw, provider = await policy_synthesizer._call_llm_json(
        prompt, _CONTRADICTION_VERIFY_SCHEMA
    )
    if not raw:
        return offline

    if not bool(raw.get("is_genuine_conflict")):
        return None

    sev_raw = str(raw.get("severity", "HIGH")).upper()
    severity: SeverityLevel = (
        sev_raw if sev_raw in {"CRITICAL", "HIGH", "MEDIUM", "LOW"} else "HIGH"
    )  # type: ignore[assignment]

    return ConfirmedContradiction(
        is_cross_document=pair.is_cross_document,
        target_policy_id=pair.target_policy_id,
        target_policy_title=pair.target_policy_title,
        source_section=pair.source_section,
        source_excerpt=pair.source_excerpt,
        target_section=pair.target_section,
        target_excerpt=pair.target_excerpt,
        nli_score=round(pair.nli_score, 4),
        severity=severity,
        conflict_summary=str(raw.get("conflict_summary") or (offline.conflict_summary if offline else "")).strip(),
        recommended_fix=str(raw.get("recommended_fix") or (offline.recommended_fix if offline else "")).strip(),
        verification_backend=(
            f"mdeberta_nli+{provider}"
            if nli_backend.startswith("mdeberta_nli")
            else f"hybrid_vector+{provider}"
        ),
    )


async def detect_contradictions(
    *,
    statements: list[PolicyStatementItem],
    predictions: list[PolicyStatementPrediction],
    statement_embeddings: dict[int, list[float]] | None = None,
    workspace_id: str | None = None,
    current_policy_id: str | None = None,
    workspace_statements_override: list[WorkspaceStatementRecord] | None = None,
    check_cross_doc_contradictions: bool = True,
    language: Literal["ro", "en"] = "ro",
) -> ContradictionEngineResult:
    """Execute Stage B5 intra-document and cross-document contradiction detection."""
    pred_by_idx = {p.statement_index: p for p in predictions}
    normative: list[PolicyStatementItem] = [
        stmt
        for stmt in statements
        if (
            pred_by_idx.get(stmt.statement_index) is not None
            and pred_by_idx[stmt.statement_index].statement_type in NORMATIVE_STATEMENT_TYPES
            and len((stmt.redacted_text or stmt.original_text).strip()) >= 18
        )
    ]

    if not normative:
        return ContradictionEngineResult(
            contradictions=[],
            candidate_pairs_evaluated=0,
            consistency_sub_score=100,
            nli_backend_used="skipped_no_normative_statements",
        )

    # Ensure embeddings exist for every normative statement (reusing Stage B4 cache!)
    embeddings: dict[int, list[float]] = dict(statement_embeddings or {})
    missing_embed = [s for s in normative if s.statement_index not in embeddings]
    if missing_embed:
        texts = [
            f"[{s.section_heading}] {s.redacted_text or s.original_text}"
            if s.section_heading
            else (s.redacted_text or s.original_text)
            for s in missing_embed
        ]
        vecs = BgeM3Embedder.encode_batch(texts, batch_size=16)
        for s, v in zip(missing_embed, vecs, strict=True):
            embeddings[s.statement_index] = v

    # Load existing workspace statements for cross-document contradiction checks
    if workspace_statements_override is not None:
        workspace_stmts = workspace_statements_override if check_cross_doc_contradictions else []
    elif check_cross_doc_contradictions and workspace_id:
        workspace_stmts = load_workspace_statements(
            workspace_id, exclude_policy_id=current_policy_id
        )
    else:
        workspace_stmts = []

    # Precompute folded text & domain topics
    norm_folded = {
        s.statement_index: _fold_diacritics(
            f"{s.section_heading or ''} {s.redacted_text or s.original_text}"
        ).lower()
        for s in normative
    }
    norm_topics = {idx: _extract_topics(txt) for idx, txt in norm_folded.items()}

    candidates: list[CandidateConflictPair] = []

    def _consider_pair(
        *,
        is_cross_doc: bool,
        src: PolicyStatementItem,
        tgt_policy_id: str | None,
        tgt_policy_title: str | None,
        tgt_idx: int,
        tgt_section: str | None,
        tgt_text: str,
        tgt_vec: list[float],
    ) -> None:
        src_text = (src.redacted_text or src.original_text).strip()
        tgt_clean = tgt_text.strip()
        if not src_text or not tgt_clean:
            return

        src_f = norm_folded[src.statement_index]
        tgt_f = _fold_diacritics(f"{tgt_section or ''} {tgt_clean}").lower()
        if src_f == tgt_f:
            return

        sim = _cosine_sim(embeddings.get(src.statement_index, []), tgt_vec)
        shared_topics = norm_topics[src.statement_index] & _extract_topics(tgt_f)
        det_score, cue_ro, cue_en = _analyze_deterministic_conflict(
            src_f, tgt_f, shared_topics
        )

        # Skip verbatim/near-verbatim duplicate ONLY when no numeric/polarity flip was detected
        if sim > 0.96 and det_score < 0.72:
            return

        # Keep pairs in Section 4 Stage B5 similarity band [0.62, 0.94] OR sharing concrete conflicting topics
        in_vector_band = 0.62 <= sim <= 0.94
        in_topic_conflict = bool(shared_topics and det_score >= 0.72 and sim >= 0.42)
        if not (in_vector_band or in_topic_conflict):
            return

        scope_exc = _is_legitimate_scope_differentiation(src_f, tgt_f)
        candidates.append(
            CandidateConflictPair(
                is_cross_document=is_cross_doc,
                source_statement_index=src.statement_index,
                source_section=src.section_heading,
                source_excerpt=src_text[:360],
                target_policy_id=tgt_policy_id,
                target_policy_title=tgt_policy_title,
                target_statement_index=tgt_idx,
                target_section=tgt_section,
                target_excerpt=tgt_clean[:360],
                cosine_similarity=round(sim, 4),
                shared_topics=sorted(shared_topics),
                nli_score=0.0 if scope_exc else det_score,
                cue_detail_ro=cue_ro,
                cue_detail_en=cue_en,
                is_scope_exception=scope_exc,
            )
        )

    # 1a. Intra-document candidate pairs
    for i in range(len(normative)):
        for j in range(i + 1, len(normative)):
            src = normative[i]
            tgt = normative[j]
            _consider_pair(
                is_cross_doc=False,
                src=src,
                tgt_policy_id=current_policy_id,
                tgt_policy_title=None,
                tgt_idx=tgt.statement_index,
                tgt_section=tgt.section_heading,
                tgt_text=tgt.redacted_text or tgt.original_text,
                tgt_vec=embeddings.get(tgt.statement_index, []),
            )

    # 1b. Cross-document candidate pairs against workspace library
    for src in normative:
        for ws_stmt in workspace_stmts:
            _consider_pair(
                is_cross_doc=True,
                src=src,
                tgt_policy_id=ws_stmt.policy_id,
                tgt_policy_title=ws_stmt.policy_title,
                tgt_idx=ws_stmt.statement_index,
                tgt_section=ws_stmt.section_heading,
                tgt_text=ws_stmt.text,
                tgt_vec=ws_stmt.embedding,
            )

    if not candidates:
        return ContradictionEngineResult(
            contradictions=[],
            candidate_pairs_evaluated=0,
            consistency_sub_score=100,
            nli_backend_used=local_nli_scorer.backend_name,
        )

    # Prioritize candidates with explicit topic/numeric tension + highest semantic overlap (cap 40 for NLI)
    candidates.sort(
        key=lambda c: (not c.is_scope_exception, c.nli_score, c.cosine_similarity),
        reverse=True,
    )
    nli_candidates = candidates[:40]

    # Step 2: Optional local mDeBERTa NLI Cross-Encoder scoring (respects ENABLE_LOCAL_NLI flag)
    nli_backend = local_nli_scorer.backend_name
    nli_probs = local_nli_scorer.score_contradiction_batch(
        [(c.source_excerpt, c.target_excerpt) for c in nli_candidates]
    )
    if nli_probs is not None:
        for cand, prob in zip(nli_candidates, nli_probs, strict=True):
            if cand.is_scope_exception:
                cand.nli_score = 0.0
            else:
                cand.nli_score = round(max(cand.nli_score, prob), 4)

    # Retain pairs strictly above threshold (default 0.72) and cap at max 15 pairs for LLM verification
    threshold = settings.nli_contradiction_threshold
    filtered = [
        c
        for c in nli_candidates
        if (not c.is_scope_exception and c.nli_score > threshold)
    ]
    filtered.sort(key=lambda c: c.nli_score, reverse=True)
    top_for_verify = filtered[: max(1, settings.contradiction_max_llm_pairs)]

    # Step 3: Concurrent Grounded LLM Verification
    sem = asyncio.Semaphore(max(1, settings.llm_max_concurrency))

    async def _verify_bounded(
        cand: CandidateConflictPair,
    ) -> ConfirmedContradiction | None:
        async with sem:
            return await _verify_contradiction_pair(
                cand, language=language, nli_backend=nli_backend
            )

    verified_raw = (
        await asyncio.gather(*(_verify_bounded(c) for c in top_for_verify))
        if top_for_verify
        else []
    )
    confirmed = [item for item in verified_raw if item is not None]

    high_count = sum(1 for c in confirmed if c.severity in {"CRITICAL", "HIGH"})
    med_count = sum(1 for c in confirmed if c.severity in {"MEDIUM", "LOW"})
    consistency_score = compute_consistency_sub_score(
        high_contradictions=high_count,
        medium_contradictions=med_count,
    )

    logger.info(
        "Stage B5 contradiction check complete: %d candidates -> %d confirmed (%d cross-doc) | S_consistency=%d | backend=%s",
        len(nli_candidates),
        len(confirmed),
        sum(1 for c in confirmed if c.is_cross_document),
        consistency_score,
        nli_backend,
    )

    return ContradictionEngineResult(
        contradictions=confirmed,
        candidate_pairs_evaluated=len(nli_candidates),
        consistency_sub_score=consistency_score,
        nli_backend_used=nli_backend,
    )
