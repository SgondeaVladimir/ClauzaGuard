"""Stage B4: Bidirectional Hybrid Compliance Control Gap Mapper.

Executes Control -> Policy bidirectional retrieval against the seeded
PostgreSQL `ComplianceControl` table (1024-d `BAAI/bge-m3` embeddings):
1. Loads active controls for the user's selected frameworks (`NIS2_RO`,
   `ISO_27001_2022`, `GDPR_CORP`, `CODUL_MUNCII_RO`, `SOP_QUALITY`).
2. Embeds the uploaded policy's redacted statements in one batched `BAAI/bge-m3`
   call (reusable downstream by Stage B5 Contradiction Engine).
3. Fuses dense cosine similarity + diacritic-folded RO/EN lexical overlap via
   Reciprocal Rank Fusion (RRF) to select top-3 candidate policy statements.
4. Evaluates mandatory criteria & statutory thresholds to assign:
   - COVERED (1.0 credit)
   - PARTIAL (0.45 credit)
   - MISSING (0.0 credit — semantic match < 0.58 or verified absent)
   - CONFLICTING (0.0 credit — policy explicitly violates statutory requirement)
"""

from __future__ import annotations

import logging
import math
import re
from typing import Literal

import psycopg
from pydantic import BaseModel, Field

from app.business_pipeline.policy_classifier import (
    PolicyStatementItem,
    PolicyStatementPrediction,
)
from app.core.config import settings
from app.pipeline.classifier import _fold_diacritics
from app.pipeline.rag_retriever import BgeM3Embedder

logger = logging.getLogger("clauzaguard.business.gap_mapper")

CoverageStatus = Literal["COVERED", "PARTIAL", "MISSING", "CONFLICTING"]

# Semantic match threshold per BUSINESS_MODE_SPEC.md Section 4 Stage B4
MIN_SEMANTIC_COVERAGE_THRESHOLD = 0.58
RRF_K = 60

_STOPWORDS = {
    # Romanian
    "si", "sau", "de", "la", "in", "din", "cu", "pe", "pentru", "care", "ale", "al",
    "ai", "a", "un", "una", "unei", "unui", "cel", "cea", "cei", "cele", "prin", "catre",
    "este", "sunt", "fi", "fost", "vor", "va", "se", "sa", "nu", "mai", "daca",
    "ca", "au", "fara", "sub", "dupa", "asupra", "privind", "toate", "orice", "acest",
    "acesta", "aceasta", "acestor", "lor", "lui", "ei", "inainte", "intre", "doar",
    # English
    "the", "and", "or", "of", "to", "for", "on", "with", "by", "from", "at",
    "as", "is", "are", "be", "must", "shall", "should", "may", "will", "any", "all",
    "that", "this", "these", "those", "their", "its", "an", "not", "if", "when", "where",
    "per", "under", "within", "into", "over", "about", "such", "other", "have", "has",
}

_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")


class LoadedComplianceControl(BaseModel):
    """ComplianceControl row loaded from PostgreSQL with its 1024-d embedding."""

    id: str
    framework: str
    control_code: str
    title: str
    category: str
    language: str
    requirement_text: str
    mandatory_criteria: list[str] = Field(default_factory=list)
    statutory_reference: str
    embedding: list[float] = Field(default_factory=list, exclude=True)


class CandidateStatementMatch(BaseModel):
    statement_index: int
    section_heading: str | None = None
    excerpt: str
    cosine_similarity: float
    lexical_overlap: float
    rrf_score: float


class ControlAssessmentItem(BaseModel):
    """Stage B4 assessment result for a single framework ComplianceControl."""

    control_id: str
    control_code: str
    framework: str
    control_title: str
    category: str
    statutory_reference: str
    mandatory_criteria: list[str] = Field(default_factory=list)
    status: CoverageStatus
    similarity_score: float = 0.0
    matched_section: str | None = None
    matched_statement_index: int | None = None
    evidence_snippet: str | None = None
    gap_explanation: str | None = None
    drafted_clause: str | None = None
    top_candidates: list[CandidateStatementMatch] = Field(default_factory=list)


class GapMappingResult(BaseModel):
    """Aggregate Stage B4 bidirectional mapping output."""

    target_frameworks: list[str]
    assessments: list[ControlAssessmentItem]
    compliance_sub_score: int = Field(ge=0, le=100)
    covered_count: int = 0
    partial_count: int = 0
    missing_count: int = 0
    conflicting_count: int = 0
    # Cached statement embeddings (statement_index -> 1024-d vector) for Stage B5 reuse
    statement_embeddings: dict[int, list[float]] = Field(
        default_factory=dict, exclude=True
    )


def _parse_pgvector_text(raw: str) -> list[float]:
    stripped = raw.strip().strip("[]")
    if not stripped:
        return []
    return [float(x) for x in stripped.split(",")]


def _cosine_sim(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a <= 1e-9 or norm_b <= 1e-9:
        return 0.0
    return dot / (norm_a * norm_b)


def _tokenize_keywords(text: str) -> set[str]:
    folded = _fold_diacritics(text).lower()
    return {
        tok
        for tok in _TOKEN_RE.findall(folded)
        if tok not in _STOPWORDS and not tok.isdigit()
    }


def _to_stem(token: str) -> str:
    """Light RO/EN morphology stem so inflected nouns match cleanly (e.g. transferuri -> transf)."""
    return token[:6] if len(token) >= 6 else token


def _compute_framework_boilerplate_tokens(
    controls: list[LoadedComplianceControl],
) -> dict[str, set[str]]:
    """Identify domain-generic boilerplate tokens appearing in >= 35% of controls in a framework
    (e.g. 'gdpr', 'personal', 'data', 'date', 'regulament', 'intern', 'angajator', 'salariat').

    Filtering these low-IDF tokens prevents unrelated controls from falsely matching on shared
    framework vocabulary alone.
    """
    by_fw: dict[str, list[LoadedComplianceControl]] = {}
    for ctrl in controls:
        by_fw.setdefault(ctrl.framework, []).append(ctrl)

    boilerplate: dict[str, set[str]] = {}
    for fw, fw_controls in by_fw.items():
        n = len(fw_controls)
        if n < 4:
            boilerplate[fw] = set()
            continue
        df: dict[str, int] = {}
        for ctrl in fw_controls:
            toks = _tokenize_keywords(
                f"{ctrl.title} {ctrl.category} {ctrl.requirement_text} {' '.join(ctrl.mandatory_criteria)}"
            )
            for t in toks:
                stem = _to_stem(t)
                df[stem] = df.get(stem, 0) + 1
        threshold = max(3, math.ceil(n * 0.35))
        boilerplate[fw] = {stem for stem, count in df.items() if count >= threshold}
    return boilerplate


def load_controls_for_frameworks(
    frameworks: list[str],
) -> list[LoadedComplianceControl]:
    """Load seeded ComplianceControl rows and their 1024-d embeddings from PostgreSQL."""
    normalized = [fw.strip().upper() for fw in frameworks if fw and fw.strip()]
    if not normalized:
        return []

    sql = """
        SELECT
            id,
            framework::text,
            "controlCode",
            title,
            category,
            language,
            "requirementText",
            "mandatoryCriteria",
            "statutoryReference",
            embedding::text
        FROM "ComplianceControl"
        WHERE framework::text = ANY(%s)
        ORDER BY framework::text, "controlCode";
    """

    controls: list[LoadedComplianceControl] = []
    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute(sql, (normalized,))
        for row in cur.fetchall():
            controls.append(
                LoadedComplianceControl(
                    id=row[0],
                    framework=row[1],
                    control_code=row[2],
                    title=row[3],
                    category=row[4],
                    language=row[5],
                    requirement_text=row[6],
                    mandatory_criteria=list(row[7] or []),
                    statutory_reference=row[8],
                    embedding=_parse_pgvector_text(row[9]),
                )
            )
    return controls


def load_control_by_code(control_code: str) -> LoadedComplianceControl | None:
    """Look up a single verified ComplianceControl by unique controlCode."""
    sql = """
        SELECT
            id,
            framework::text,
            "controlCode",
            title,
            category,
            language,
            "requirementText",
            "mandatoryCriteria",
            "statutoryReference",
            embedding::text
        FROM "ComplianceControl"
        WHERE "controlCode" = %s
        LIMIT 1;
    """
    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute(sql, (control_code.strip(),))
        row = cur.fetchone()
        if not row:
            return None
        return LoadedComplianceControl(
            id=row[0],
            framework=row[1],
            control_code=row[2],
            title=row[3],
            category=row[4],
            language=row[5],
            requirement_text=row[6],
            mandatory_criteria=list(row[7] or []),
            statutory_reference=row[8],
            embedding=_parse_pgvector_text(row[9]),
        )


def list_valid_control_codes() -> set[str]:
    """Return all seeded ComplianceControl codes for zero-hallucination citation filtering."""
    with psycopg.connect(settings.psycopg_dsn) as conn, conn.cursor() as cur:
        cur.execute('SELECT "controlCode" FROM "ComplianceControl";')
        return {row[0] for row in cur.fetchall()}


# --- Control-Specific Statutory Threshold & Conflict Evaluators ---

_STATUTORY_CHECKS: dict[
    str,
    dict[str, object],
] = {
    "NIS2_RO_ART13_24H": {
        "required_patterns": [
            re.compile(r"\b24\s*(?:de\s+)?(?:ore|h|hours?)\b"),
            re.compile(r"\b(?:dnsc|avertizare\s+timpurie|early\s+warning|pnrisc)\b"),
        ],
        "conflict_pattern": re.compile(
            r"(?:dnsc|incident|notific)[^.]{0,90}\b(?:[4-9]|1\d|30)\s*(?:zile|days)\b"
        ),
        "missing_ro": "Lipsește obligația imperativă de avertizare timpurie către DNSC în maximum 24 de ore de la detectarea unui incident semnificativ (OUG 155/2024 Art. 13).",
        "missing_en": "Missing mandatory 24-hour early warning obligation to DNSC upon becoming aware of a significant incident (GEO 155/2024 Art. 13).",
    },
    "NIS2_RO_ART13_72H": {
        "required_patterns": [
            re.compile(r"\b72\s*(?:de\s+)?(?:ore|h|hours?)\b"),
            re.compile(r"\b(?:dnsc|notificare|notification|ioc|compromitere)\b"),
        ],
        "conflict_pattern": re.compile(
            r"(?:dnsc|incident|notific)[^.]{0,90}\b(?:[4-9]|1\d|30)\s*(?:zile|days)\b"
        ),
        "missing_ro": "Lipsește termenul legal de 72 de ore pentru notificarea oficială a incidentului către DNSC cu evaluarea impactului și indicatorii de compromitere (IoC).",
        "missing_en": "Missing mandatory 72-hour formal incident notification deadline to DNSC including impact assessment and IoCs.",
    },
    "NIS2_RO_ART13_FINAL_REPORT": {
        "required_patterns": [
            re.compile(r"\b(?:o\s+luna|1\s+luna|30\s+(?:de\s+)?zile|one\s+month|1\s+month|30\s+days)\b"),
            re.compile(r"\b(?:raport\s+final|final\s+report|cauza\s+radacina|root\s+cause)\b"),
        ],
        "missing_ro": "Lipsește obligația de transmitere a raportului final către DNSC în cel mult o lună (cauză rădăcină și măsuri de remediere).",
        "missing_en": "Missing 1-month final incident report requirement to DNSC (root cause and remediation actions).",
    },
    "NIS2_RO_ART11_BCP_BACKUP": {
        "required_patterns": [
            re.compile(r"\b(?:backup|copii(?:le)?\s+de\s+rezerva)\b"),
            re.compile(r"\b(?:restaur|restore|testat|testare|testing|imutabil|immutable|offsite|izolat|rto|rpo)\b"),
        ],
        "missing_ro": "Măsurile de backup nu specifică clar izolarea/criptarea copiilor de rezervă, obiectivele RTO/RPO sau testarea periodică documentată a restaurării.",
        "missing_en": "Backup coverage omits offsite/immutable protection, measurable RTO/RPO targets, or documented periodic restore testing.",
    },
    "ISO27001_A8_13": {
        "required_patterns": [
            re.compile(r"\b(?:backup|copii(?:le)?\s+de\s+rezerva)\b"),
            re.compile(r"\b(?:restaur|restore|testat|testare|testing|offsite|imutabil|immutable)\b"),
        ],
        "missing_ro": "Politica de backup (ISO 27001 A.8.13) trebuie să includă frecvența exactă, protecția offsite/criptată și testarea periodică a restaurării.",
        "missing_en": "Backup policy (ISO 27001 A.8.13) must specify exact cadence, encrypted/offsite protection, and periodic restore testing.",
    },
    "NIS2_RO_ART11_MFA_COMMS": {
        "required_patterns": [
            re.compile(r"\b(?:mfa|multi[\-\s]?factor|2fa|doi\s+factori|autentificare\s+cu\s+mai\s+multi\s+factori)\b"),
        ],
        "missing_ro": "Lipsește obligativitatea autentificării multi-factor (MFA) pentru accesul la distanță, conturile privilegiate și sistemele critice.",
        "missing_en": "Missing mandatory Multi-Factor Authentication (MFA) requirement for remote access, privileged accounts, and critical systems.",
    },
    "NIS2_RO_ART11_SUPPLY_CHAIN": {
        "required_patterns": [
            re.compile(r"\b(?:furnizor|supplier|vendor|tert|third[\-\s]?party|lant(?:ul)?\s+de\s+aprovizionare|supply\s+chain)\b"),
            re.compile(r"\b(?:evaluar|assess|audit|clauz|contract|sla|incident|due\s+diligence)\b"),
        ],
        "missing_ro": "Lipsesc controalele privind securitatea lanțului de aprovizionare (evaluarea furnizorilor critici și clauze contractuale de securitate/notificare incidente).",
        "missing_en": "Missing supply-chain security controls (critical vendor risk due diligence and contractual security/breach SLA clauses).",
    },
    "GDPR_ART33_72H_BREACH": {
        "required_patterns": [
            re.compile(r"\b72\s*(?:de\s+)?(?:ore|h|hours?)\b"),
            re.compile(r"\b(?:anspdcp|autoritat(?:ea|ii)\s+de\s+supraveghere|supervisory\s+authority)\b"),
        ],
        "conflict_pattern": re.compile(
            r"(?:anspdcp|bresa|breach)[^.]{0,90}\b(?:[4-9]|1\d|30)\s*(?:zile|days)\b"
        ),
        "missing_ro": "Lipsește obligația de notificare a încălcărilor de date personale către ANSPDCP în maximum 72 de ore și registrul intern al breșelor (GDPR Art. 33).",
        "missing_en": "Missing mandatory 72-hour personal data breach notification to ANSPDCP and internal breach register (GDPR Art. 33).",
    },
    "GDPR_ART15_22_DSAR": {
        "required_patterns": [
            re.compile(r"\b(?:1\s+luna|o\s+luna|30\s+(?:de\s+)?zile|1\s+month|one\s+month|30\s+days)\b"),
            re.compile(r"\b(?:acces|rectificare|stergere|portabilitate|dsar|erasure|access\s+request)\b"),
        ],
        "missing_ro": "Lipsește procedura documentată cu termen maxim de 1 lună pentru soluționarea cererilor persoanelor vizate (DSAR — GDPR Art. 12–22).",
        "missing_en": "Missing documented 1-month SLA workflow for handling Data Subject Access & Erasure Requests (DSAR — GDPR Art. 12–22).",
    },
    "GDPR_RO_EMPLOYEE_MONITORING": {
        "required_patterns": [
            re.compile(r"\b30\s*(?:de\s+)?(?:zile|days)\b"),
            re.compile(r"\b(?:monitoriz|cctv|supravegh)\b"),
        ],
        "conflict_pattern": re.compile(
            r"(?:monitorizare\s+ascunsa|covert\s+surveillance|(?:cctv|monitoriz)[^.]{0,60}\b(?:60|90|180|365)\s*(?:de\s+)?(?:zile|days)\b)"
        ),
        "missing_ro": "Politica nu include garanțiile din Legea 190/2018 Art. 5 (informare prealabilă, consultare reprezentanți salariați și retenție maximă 30 zile).",
        "missing_en": "Policy omits Romanian Law 190/2018 Art. 5 workplace monitoring safeguards (prior notice, employee consultation, 30-day max retention).",
    },
    "CM_ART242_F_LAWFUL_SANCTIONS": {
        "required_patterns": [
            re.compile(r"\b(?:avertisment\s+scris|retrogradar|reducere(?:a)?\s+salariu|5[\-\s]*10%|desfacere(?:a)?\s+disciplinara|art\.?\s*248)\b"),
        ],
        "conflict_pattern": re.compile(
            r"(?:amend[ae]\s+disciplinar[ae]|retin(?:ere|e)\s+(?:direct\s+)?din\s+salariu|disciplinary\s+fine|salary\s+fine)"
        ),
        "missing_ro": "Regulamentul nu enumeră sancțiunile disciplinare limitative din Codul Muncii Art. 248 (fără amenzi disciplinare nelegale).",
        "missing_en": "Internal Regulation does not enumerate strictly lawful sanctions under Labor Code Art. 248 (prohibiting illegal salary fines).",
    },
    "CM_ART242_G_DISCIPLINARY_PROCEDURE": {
        "required_patterns": [
            re.compile(r"\b(?:cercetar(?:e|ea|ii)\s+disciplinara(?:\s+prealabila)?|prior\s+disciplinary\s+investigation)\b"),
            re.compile(r"\b(?:convocar|summons|aparar|defense|comisi|30\s+(?:de\s+)?zile)\b"),
        ],
        "conflict_pattern": re.compile(
            r"(?:fara\s+(?:a\s+mai\s+fi\s+necesara\s+)?cercetare\s+disciplinara|without\s+(?:prior\s+)?disciplinary\s+(?:investigation|hearing))"
        ),
        "missing_ro": "Lipsește procedura obligatorie a cercetării disciplinare prealabile (convocare scrisă, drept la apărare, termen 30 zile — Codul Muncii Art. 251–252).",
        "missing_en": "Missing mandatory prior disciplinary investigation procedure (written summons, right to defense, 30-day decision limit — Art. 251–252).",
    },
}


def compute_compliance_sub_score(
    assessments: list[ControlAssessmentItem],
    *,
    sop_procedural_score: int | None = None,
    target_frameworks: list[str] | None = None,
) -> int:
    """Compute Stage B6 deterministic Compliance Sub-Score (0-100).

    - COVERED: 1.0 credit
    - PARTIAL: 0.45 credit
    - MISSING / CONFLICTING: 0.0 credit
    - If ONLY `SOP_QUALITY` is selected and `sop_procedural_score` is available,
      blends/uses SOP procedural completeness per Section 4 Stage B6.
    """
    normalized_fws = [fw.upper() for fw in (target_frameworks or [])]
    if normalized_fws == ["SOP_QUALITY"] and sop_procedural_score is not None:
        if not assessments:
            return max(0, min(100, sop_procedural_score))
        ctrl_credits = sum(
            1.0 if a.status == "COVERED" else 0.45 if a.status == "PARTIAL" else 0.0
            for a in assessments
        )
        ctrl_score = round((ctrl_credits / len(assessments)) * 100)
        return max(0, min(100, round(0.5 * sop_procedural_score + 0.5 * ctrl_score)))

    if not assessments:
        return 100 if sop_procedural_score is None else max(0, min(100, sop_procedural_score))

    credits = sum(
        1.0 if a.status == "COVERED" else 0.45 if a.status == "PARTIAL" else 0.0
        for a in assessments
    )
    return max(0, min(100, round((credits / len(assessments)) * 100)))


def map_compliance_gaps(
    *,
    statements: list[PolicyStatementItem],
    predictions: list[PolicyStatementPrediction],
    target_frameworks: list[str],
    language: Literal["ro", "en"] = "ro",
    sop_procedural_score: int | None = None,
) -> GapMappingResult:
    """Execute Stage B4 bidirectional Control -> Policy gap mapping."""
    is_ro = language == "ro"
    controls = load_controls_for_frameworks(target_frameworks)
    if not controls:
        return GapMappingResult(
            target_frameworks=target_frameworks,
            assessments=[],
            compliance_sub_score=compute_compliance_sub_score(
                [],
                sop_procedural_score=sop_procedural_score,
                target_frameworks=target_frameworks,
            ),
        )

    pred_by_idx = {p.statement_index: p for p in predictions}

    # Filter non-metadata statements with meaningful text for embedding
    searchable: list[PolicyStatementItem] = []
    for stmt in statements:
        pred = pred_by_idx.get(stmt.statement_index)
        if pred and pred.statement_type == "METADATA":
            continue
        txt = (stmt.redacted_text or stmt.original_text).strip()
        if len(txt) >= 15:
            searchable.append(stmt)

    # Batch-embed searchable statements once via BAAI/bge-m3 (cached for Stage B5 reuse!)
    statement_embeddings: dict[int, list[float]] = {}
    searchable_texts = [
        f"[{s.section_heading}] {s.redacted_text or s.original_text}"
        if s.section_heading
        else (s.redacted_text or s.original_text)
        for s in searchable
    ]
    if searchable_texts:
        raw_vecs = BgeM3Embedder.encode_batch(searchable_texts, batch_size=16)
        for stmt, vec in zip(searchable, raw_vecs, strict=True):
            statement_embeddings[stmt.statement_index] = vec

    # Pre-tokenize statements once for fast lexical RRF fusion & stem-based specificity matching
    stmt_tokens: dict[int, set[str]] = {
        s.statement_index: _tokenize_keywords(
            f"{s.section_heading or ''} {s.redacted_text or s.original_text}"
        )
        for s in searchable
    }
    stmt_stems: dict[int, set[str]] = {
        idx: {_to_stem(t) for t in toks}
        for idx, toks in stmt_tokens.items()
    }
    stmt_folded: dict[int, str] = {
        s.statement_index: _fold_diacritics(
            f"{s.section_heading or ''} {s.redacted_text or s.original_text}"
        ).lower()
        for s in searchable
    }
    full_folded = " ".join(stmt_folded.values())
    fw_boilerplate = _compute_framework_boilerplate_tokens(controls)

    assessments: list[ControlAssessmentItem] = []

    for ctrl in controls:
        bp = fw_boilerplate.get(ctrl.framework, set())
        raw_ctrl_tokens = _tokenize_keywords(
            f"{ctrl.title} {ctrl.category} {ctrl.requirement_text} {' '.join(ctrl.mandatory_criteria)}"
        )
        # Distinctive (high-IDF) stems for this specific control
        ctrl_distinctive_stems = {
            _to_stem(t) for t in raw_ctrl_tokens if _to_stem(t) not in bp
        }
        if not ctrl_distinctive_stems:
            ctrl_distinctive_stems = {_to_stem(t) for t in raw_ctrl_tokens}

        title_distinctive_stems = {
            _to_stem(t)
            for t in _tokenize_keywords(ctrl.title)
            if _to_stem(t) not in bp
        }

        # Rank all searchable statements by dense cosine similarity and distinctive lexical overlap
        dense_scores: list[tuple[int, float]] = []
        lex_scores: list[tuple[int, float]] = []

        for stmt in searchable:
            s_idx = stmt.statement_index
            cos = _cosine_sim(ctrl.embedding, statement_embeddings.get(s_idx, []))
            overlap = (
                len(ctrl_distinctive_stems & stmt_stems[s_idx])
                / max(1, min(len(ctrl_distinctive_stems), 12))
                if ctrl_distinctive_stems
                else 0.0
            )
            dense_scores.append((s_idx, cos))
            lex_scores.append((s_idx, overlap))

        dense_scores.sort(key=lambda x: x[1], reverse=True)
        lex_scores.sort(key=lambda x: x[1], reverse=True)

        dense_rank = {idx: rank for rank, (idx, _) in enumerate(dense_scores, start=1)}
        lex_rank = {idx: rank for rank, (idx, _) in enumerate(lex_scores, start=1)}
        dense_map = dict(dense_scores)
        lex_map = dict(lex_scores)
        stmt_by_idx = {s.statement_index: s for s in searchable}

        fused: list[CandidateStatementMatch] = []
        for s_idx, cos in dense_map.items():
            lex = lex_map[s_idx]
            rrf = (1.0 / (RRF_K + dense_rank[s_idx])) + (
                0.75 / (RRF_K + lex_rank[s_idx]) if lex > 0 else 0.0
            )
            stmt_obj = stmt_by_idx[s_idx]
            fused.append(
                CandidateStatementMatch(
                    statement_index=s_idx,
                    section_heading=stmt_obj.section_heading,
                    excerpt=(stmt_obj.redacted_text or stmt_obj.original_text)[:320],
                    cosine_similarity=round(cos, 4),
                    lexical_overlap=round(lex, 4),
                    rrf_score=round(rrf, 5),
                )
            )

        fused.sort(key=lambda m: (m.rrf_score, m.cosine_similarity), reverse=True)
        top_3 = fused[:3]

        best = top_3[0] if top_3 else None
        best_cos = best.cosine_similarity if best else 0.0
        best_lex = best.lexical_overlap if best else 0.0

        combined_top_folded = " ".join(stmt_folded[c.statement_index] for c in top_3)
        combined_top_stems: set[str] = set()
        for c in top_3:
            combined_top_stems |= stmt_stems[c.statement_index]

        rule = _STATUTORY_CHECKS.get(ctrl.control_code)

        # 1. Check explicit statutory CONFLICT first
        is_conflicting = False
        if rule and "conflict_pattern" in rule:
            conflict_re = rule["conflict_pattern"]
            if isinstance(conflict_re, re.Pattern) and (
                conflict_re.search(combined_top_folded) or conflict_re.search(full_folded)
            ):
                is_conflicting = True

        # Precompute distinctive topic & mandatory-criteria signal to distinguish genuine
        # partial coverage from absent controls matching only framework boilerplate.
        title_hits = len(title_distinctive_stems & combined_top_stems)
        distinctive_hits = len(ctrl_distinctive_stems & combined_top_stems)

        rule_matched_patterns = 0
        rule_total_patterns = 0
        if rule and "required_patterns" in rule:
            patterns = rule["required_patterns"]
            if isinstance(patterns, list):
                rule_total_patterns = len(patterns)
                rule_matched_patterns = sum(
                    1
                    for p in patterns
                    if isinstance(p, re.Pattern) and bool(p.search(combined_top_folded))
                )

        crit_hits = 0
        for crit in ctrl.mandatory_criteria:
            c_stems = {
                _to_stem(t) for t in _tokenize_keywords(crit) if _to_stem(t) not in bp
            }
            if not c_stems:
                c_stems = {_to_stem(t) for t in _tokenize_keywords(crit)}
            if not c_stems:
                continue
            matched_c = len(c_stems & combined_top_stems)
            if matched_c >= 2 or (len(c_stems) <= 5 and matched_c >= 1) or (matched_c / len(c_stems) >= 0.22):
                crit_hits += 1

        # Determine whether the control topic is genuinely absent (MISSING):
        # - No candidates, OR cosine < 0.58 with low distinctive lexical overlap, OR
        # - Statutory rule has 0 matched patterns (topic itself absent) and weak semantic match (< 0.72), OR
        # - Generic control has 0 title hits & 0 criteria hits with modest semantic match (< 0.68).
        is_missing = (
            not best
            or (best_cos < MIN_SEMANTIC_COVERAGE_THRESHOLD and best_lex < 0.22)
            or (rule_total_patterns > 0 and rule_matched_patterns == 0 and best_cos < 0.72)
            or (
                rule_total_patterns == 0
                and title_hits == 0
                and crit_hits == 0
                and distinctive_hits <= 1
                and best_cos < 0.68
            )
            or (
                rule_total_patterns == 0
                and title_hits == 0
                and best_lex < 0.10
                and best_cos < 0.68
            )
        )

        status: CoverageStatus
        gap_explanation: str | None = None

        if is_conflicting:
            status = "CONFLICTING"
            gap_explanation = (
                f"Politica conține prevederi care contravin direct cerinței {ctrl.statutory_reference}."
                if is_ro
                else f"Policy contains provisions directly conflicting with {ctrl.statutory_reference}."
            )
        elif is_missing:
            status = "MISSING"
            if rule:
                gap_explanation = str(rule["missing_ro"] if is_ro else rule["missing_en"])
            else:
                gap_explanation = (
                    f"Nu a fost identificată nicio prevedere în document care să acopere controlul «{ctrl.title.split(' / ')[0]}» ({ctrl.statutory_reference})."
                    if is_ro
                    else f"No policy statement found covering '{ctrl.title.split(' / ')[-1]}' ({ctrl.statutory_reference})."
                )
        else:
            # Topic is present; verify mandatory sub-criteria & binding quality
            primary_pred = pred_by_idx.get(best.statement_index)
            primary_has_vague_sla_or_modal = bool(
                primary_pred
                and (
                    "AMBIGUOUS_VAGUE" in primary_pred.defect_labels
                    or "MISSING_SLA" in primary_pred.defect_labels
                )
            )
            primary_has_critical_owner_gap = bool(
                primary_pred
                and "MISSING_OWNER" in primary_pred.defect_labels
                and primary_pred.severity in {"CRITICAL", "HIGH"}
            )

            if rule_total_patterns > 0:
                criteria_satisfied = rule_matched_patterns == rule_total_patterns
            else:
                required_hits = max(1, math.ceil(len(ctrl.mandatory_criteria) * 0.5))
                criteria_satisfied = (
                    best_cos >= 0.64 and crit_hits >= required_hits and (title_hits >= 1 or best_lex >= 0.16)
                )

            if (
                criteria_satisfied
                and not primary_has_vague_sla_or_modal
                and not primary_has_critical_owner_gap
            ):
                status = "COVERED"
                gap_explanation = None
            else:
                status = "PARTIAL"
                if rule and not criteria_satisfied:
                    gap_explanation = str(
                        rule["missing_ro"] if is_ro else rule["missing_en"]
                    )
                elif primary_has_vague_sla_or_modal:
                    gap_explanation = (
                        f"Subiectul controlului ({ctrl.control_code}) este menționat, dar formularea este vagă sau lipsită de termene SLA concrete și obligatorii."
                        if is_ro
                        else f"Control topic ({ctrl.control_code}) is mentioned, but wording is non-binding or lacks concrete measurable SLAs."
                    )
                else:
                    gap_explanation = (
                        f"Subiectul este menționat parțial, dar nu îndeplinește toate criteriile obligatorii ale {ctrl.statutory_reference} (ex. responsabil nominal, prag numeric sau dovadă de audit)."
                        if is_ro
                        else f"Topic is partially referenced, but omits mandatory criteria required by {ctrl.statutory_reference} (e.g., named owner, concrete SLA, or retained audit evidence)."
                    )

        assessments.append(
            ControlAssessmentItem(
                control_id=ctrl.id,
                control_code=ctrl.control_code,
                framework=ctrl.framework,
                control_title=ctrl.title,
                category=ctrl.category,
                statutory_reference=ctrl.statutory_reference,
                mandatory_criteria=ctrl.mandatory_criteria,
                status=status,
                similarity_score=round(best_cos, 4),
                matched_section=best.section_heading if best and status != "MISSING" else None,
                matched_statement_index=(
                    best.statement_index if best and status != "MISSING" else None
                ),
                evidence_snippet=best.excerpt if best and status != "MISSING" else None,
                gap_explanation=gap_explanation,
                top_candidates=top_3 if status != "MISSING" else [],
            )
        )

    covered = sum(1 for a in assessments if a.status == "COVERED")
    partial = sum(1 for a in assessments if a.status == "PARTIAL")
    missing = sum(1 for a in assessments if a.status == "MISSING")
    conflicting = sum(1 for a in assessments if a.status == "CONFLICTING")

    compliance_score = compute_compliance_sub_score(
        assessments,
        sop_procedural_score=sop_procedural_score,
        target_frameworks=target_frameworks,
    )

    logger.info(
        "Stage B4 gap mapping complete (%s): %d controls -> %d COVERED, %d PARTIAL, %d MISSING, %d CONFLICTING | S_compliance=%d",
        ",".join(target_frameworks),
        len(assessments),
        covered,
        partial,
        missing,
        conflicting,
        compliance_score,
    )

    return GapMappingResult(
        target_frameworks=target_frameworks,
        assessments=assessments,
        compliance_sub_score=compliance_score,
        covered_count=covered,
        partial_count=partial,
        missing_count=missing,
        conflicting_count=conflicting,
        statement_embeddings=statement_embeddings,
    )
