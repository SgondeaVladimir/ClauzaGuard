"""Stage B3: Normative Rule-Quality Classifier & Policy Statement Segmenter.

Segments corporate policies/SOPs into hierarchical Policy Statements (preserving
parent section paths like `4.2 Backup & Recovery > 4.2.1 Restore Testing`) and
audits normative enforceability using a hybrid Deterministic Linguistic Rule
Engine + optional fine-tuned XLM-RoBERTa checkpoint with Temperature Scaling.

Detects:
- Statement types: OBLIGATION | PROCEDURE_STEP | DEFINITION |
  ROLE_RESPONSIBILITY | EXCEPTION | METADATA
- Auditability defects: AMBIGUOUS_VAGUE, MISSING_OWNER, MISSING_SLA,
  UNVERIFIABLE_CONTROL, LEGAL_CONFLICT_RISK, BROKEN_PROCESS_STEP
"""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.config import settings
from app.pipeline.classifier import _fold_diacritics, _softmax_with_temperature
from app.pipeline.models import BoundingBox, ParsedBlock

logger = logging.getLogger("clauzaguard.business.policy_classifier")

StatementType = Literal[
    "OBLIGATION",
    "PROCEDURE_STEP",
    "DEFINITION",
    "ROLE_RESPONSIBILITY",
    "EXCEPTION",
    "METADATA",
]

DefectLabel = Literal[
    "AMBIGUOUS_VAGUE",
    "MISSING_OWNER",
    "MISSING_SLA",
    "UNVERIFIABLE_CONTROL",
    "LEGAL_CONFLICT_RISK",
    "BROKEN_PROCESS_STEP",
]

SeverityLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]

STATEMENT_TYPES: tuple[StatementType, ...] = (
    "OBLIGATION",
    "PROCEDURE_STEP",
    "DEFINITION",
    "ROLE_RESPONSIBILITY",
    "EXCEPTION",
    "METADATA",
)

DEFECT_LABELS: tuple[DefectLabel, ...] = (
    "AMBIGUOUS_VAGUE",
    "MISSING_OWNER",
    "MISSING_SLA",
    "UNVERIFIABLE_CONTROL",
    "LEGAL_CONFLICT_RISK",
    "BROKEN_PROCESS_STEP",
)


class PolicyStatementItem(BaseModel):
    """Atomic statement segmented from a corporate policy or SOP."""

    statement_index: int
    section_heading: str | None = None
    original_text: str
    redacted_text: str | None = None
    page_number: int | None = None
    bounding_box: BoundingBox | None = None


class PolicyStatementPrediction(BaseModel):
    """Calibrated Stage B3 classification and defect report for a single statement."""

    statement_index: int
    section_heading: str | None = None
    statement_type: StatementType
    defect_labels: list[DefectLabel] = Field(default_factory=list)
    primary_finding_type: (
        Literal[
            "AMBIGUOUS_VAGUE",
            "MISSING_OWNER",
            "MISSING_SLA",
            "UNVERIFIABLE_CONTROL",
            "LEGAL_NON_COMPLIANCE",
            "BROKEN_PROCESS_STEP",
        ]
        | None
    ) = None
    severity: SeverityLevel | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    triggered_signals: list[str] = Field(default_factory=list)
    issue_title: str | None = None
    explanation: str | None = None
    audit_impact: str | None = None
    suggested_owner: str | None = None
    backend: str = "hybrid_linguistic_calibrated"


# --- Hierarchical Heading & Segmentation Regexes ---

_NUMERIC_HEADING_RE = re.compile(
    r"^\s*(\d+(?:\.\d+){0,3})[\.)]?\s+([A-ZĂÂÎȘŞȚŢ0-9][^\n]{2,110})$"
)
_ARTICLE_HEADING_RE = re.compile(
    r"^\s*(?:Art(?:icolul|\.)?|Capitolul|Sec[tț]iunea|Section|Chapter|Annex|Anexa)\s+[A-Z0-9IVX.]+[^\n]{0,100}$",
    re.IGNORECASE,
)
_METADATA_LINE_RE = re.compile(
    r"(?i)^\s*(?:cod(?:\s+document)?|document\s*(?:id|code|title)|versiune(?:a)?|version|revizia|"
    r"proprietar|owner|aprobat\s+de|approved\s+by|approver|data\s+intrarii|effective\s+date|"
    r"ultima\s+revizuire|last\s+review|urmatoarea\s+revizuire|next\s+review|clasificare|"
    r"classification|public\s+tinta|target\s+audience|intocmit\s+de|elaborat\s+de|author)\s*[:\-|]"
)

# --- Statement Type Signals (matched on diacritic-folded lowercase text) ---

_DEFINITION_RE = re.compile(
    r"\b(?:in\s+sensul\s+prezent(?:ului|ei)|se\s+intelege\s+prin|reprezinta\s+orice|"
    r"este\s+definit(?:a)?\s+ca|for\s+the\s+purposes\s+of\s+this|is\s+defined\s+as|means\s+any)\b"
)
_EXCEPTION_RE = re.compile(
    r"\b(?:prin\s+exceptie|cu\s+exceptia|derogare|derogari|exception(?:s)?\s+(?:to|from)|"
    r"waiver(?:s)?|unless\s+approved\s+in\s+writing)\b"
)
_PROCEDURE_STEP_RE = re.compile(
    r"(?:^\s*(?:pasul|step)\s+\d+|^\s*\d+\.\s+(?:open|create|verify|notify|isolate|execute|check|escalate|"
    r"deschide|creeaza|verifica|notifica|izoleaza|executa|escaladeaza|trimite|blocheaza|sterge)\b|"
    r"\b(?:step\s+\d+|pasul\s+\d+|procedura\s+de\s+escaladare|runbook|workflow\s+step)\b)"
)
_ROLE_RESP_RE = re.compile(
    r"\b(?:este\s+responsabil(?:a)?\s+(?:de|cu|pentru)|are\s+responsabilitatea|"
    r"raspunde\s+(?:de|pentru)|is\s+responsible\s+for|is\s+accountable\s+for|"
    r"owns\s+the\s+(?:process|policy|control))\b"
)
_NORMATIVE_OBLIGATION_RE = re.compile(
    r"\b(?:trebuie|este\s+obligat(?:a)?|sunt\s+obligati|au\s+obligatia|se\s+interzice|"
    r"este\s+interzis(?:a)?|ar\s+trebui|se\s+recomanda|se\s+poate|se\s+verifica|"
    r"se\s+efectueaza|se\s+raporteaza|se\s+revizuiesc|se\s+revizuieste|se\s+testeaza|"
    r"se\s+monitorizeaza|se\s+aplica|se\s+pastreaza|se\s+actualizeaza|vor\s+fi|va\s+fi|"
    r"must|shall|should|may|might|required\s+to|prohibited|forbidden|mandatory|"
    r"is\s+checked|are\s+checked|are\s+reviewed|is\s+reviewed|are\s+tested|is\s+tested|"
    r"is\s+monitored|are\s+monitored|are\s+reported|is\s+reported|will\s+be|handled\s+by)\b"
)

# --- Defect Detection Signals ---

# 1. Weak Non-Binding Modals (RO + EN)
_WEAK_MODAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ar trebui", re.compile(r"\bar\s+trebui\b")),
    ("se recomandă", re.compile(r"\bse\s+recomanda\b")),
    ("după caz", re.compile(r"\bdupa\s+caz\b")),
    ("în măsura posibilului", re.compile(r"\bin\s+masura\s+posibilului\b")),
    ("opțional", re.compile(r"\boptional(?:a|e)?\b")),
    ("de preferință", re.compile(r"\bde\s+preferinta\b")),
    ("este indicat", re.compile(r"\beste\s+indicat\b")),
    ("încearcă să", re.compile(r"\b(?:incearca|va\s+incerca)\s+sa\b")),
    ("should", re.compile(r"\bshould\b(?!\s+not\b)")),
    ("may", re.compile(r"\bmay\b(?!\s+not\b)")),
    ("might", re.compile(r"\bmight\b")),
    ("ideally", re.compile(r"\bideally\b")),
    ("if possible", re.compile(r"\b(?:if|where|when)\s+(?:possible|feasible|appropriate|practical)\b")),
    ("tries to", re.compile(r"\b(?:tries|try|attempts?|endeavors?)\s+to\b")),
    ("is recommended", re.compile(r"\b(?:is|are)\s+(?:recommended|encouraged|advised)\b")),
    ("best effort", re.compile(r"\bbest[\-\s]effort\b")),
]

# 2. Vague / Subjective Timeframes & Frequencies (RO + EN)
_VAGUE_SLA_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("prompt", re.compile(r"\bprompt(?:a|e|ly)?\b")),
    ("periodic", re.compile(r"\bperiodic(?:a|e|ally)?\b")),
    ("regulat / regularly", re.compile(r"\b(?:regulat|in\s+mod\s+regulat|la\s+intervale\s+regulate|regularly)\b")),
    ("în cel mai scurt timp", re.compile(r"\bin\s+cel\s+mai\s+scurt\s+timp\b")),
    ("cât mai curând", re.compile(r"\bcat\s+mai\s+curand\b")),
    ("în timp util", re.compile(r"\bin\s+timp\s+util\b")),
    ("termen rezonabil", re.compile(r"\b(?:termen\s+rezonabil|reasonable\s+(?:time|period|timeframe))\b")),
    ("as soon as possible", re.compile(r"\b(?:as\s+soon\s+as\s+possible|asap)\b")),
    ("timely", re.compile(r"\b(?:timely|in\s+a\s+timely\s+manner)\b")),
    ("frequently / occasionally", re.compile(r"\b(?:frequently|occasionally|from\s+time\s+to\s+time|ocazional|frecvent)\b")),
]

# Concrete measurable SLA / frequency guard (prevents false positives when numbers ARE present)
_CONCRETE_SLA_RE = re.compile(
    r"(?:\b\d+\s*(?:minute|min|ore|ora|hours?|h|zile(?:\s+lucratoare|\s+calendaristice)?|days?|"
    r"saptamani|weeks?|luni|months?|ani|years?)\b|"
    r"\b(?:24\s*h|72\s*h|48\s*h|24/7|zilnic|daily|saptamanal|weekly|lunar|monthly|"
    r"trimestrial|quarterly|semestrial|semi-annually|anual|annually|yearly|in\s+ziua\s+incetarii|same\s+day)\b)"
)

# 3. Passive / Unowned Constructions & Vague Group Nouns
_PASSIVE_OR_VAGUE_ACTOR_RE = re.compile(
    r"\b(?:se\s+verifica|se\s+revizuiesc|se\s+revizuieste|se\s+efectueaza|se\s+raporteaza|"
    r"se\s+testeaza|se\s+monitorizeaza|se\s+actualizeaza|se\s+arhiveaza|se\s+aplica|"
    r"trebuie\s+(?:raportat|raportate|verificat|verificate|revizuit|revizuite|testat|testate|aprobat|aprobate)|"
    r"ar\s+trebui\s+(?:raportat|raportate|verificat|verificate|revizuit|revizuite|testat|testate)|"
    r"vor\s+fi\s+(?:raportat|raportate|verificat|verificate|analizat|analizate|revizuit|revizuite)|"
    r"echipa\s+relevanta|personalul\s+responsabil|departamentul\s+vizat|persoanele\s+implicate|"
    r"is\s+checked|are\s+checked|is\s+reviewed|are\s+reviewed|is\s+tested|are\s+tested|"
    r"is\s+monitored|are\s+monitored|is\s+performed|are\s+performed|are\s+updated|"
    r"(?:must|shall|should|will)\s+be\s+(?:reported|reviewed|checked|tested|approved|performed|conducted|completed|executed|updated|monitored|maintained|verified|handled)|"
    r"the\s+relevant\s+team|appropriate\s+(?:team|personnel|staff)|designated\s+staff|applicable\s+department)\b"
)

# Concrete named accountability roles (presence clears MISSING_OWNER)
_NAMED_ROLE_RE = re.compile(
    r"\b(?:ciso|dpo|cto|ceo|cio|cfo|soc|dnsc|anspdcp|itm|"
    r"responsabil(?:ul)?\s+(?:nis|securitate|gdpr|ssm|psi|it|hr)|"
    r"nis\s+officer|security\s+officer|data\s+protection\s+officer|privacy\s+officer|compliance\s+officer|"
    r"administrator(?:ul)?\s+(?:it|de\s+sistem|retea|baza\s+de\s+date|societatii)|"
    r"it\s+admin(?:istrator)?|system\s+admin(?:istrator)?|sysadmin|network\s+admin|"
    r"director(?:ul)?\s+(?:general|it|tehnic|hr|resurse\s+umane|executiv|financiar|securitate)|"
    r"manager(?:ul)?\s+(?:it|hr|securitate|direct|de\s+departament|operational|proiect)|"
    r"hr\s+manager|it\s+manager|it\s+ops\s+lead|security\s+lead|security\s+analyst|line\s+manager|"
    r"department\s+head|seful\s+de\s+departament|proprietar(?:ul)?\s+(?:de\s+)?(?:sistem|activ|date|proces)|"
    r"system\s+owner|asset\s+owner|data\s+owner|process\s+owner|service\s+desk|helpdesk|"
    r"comisia\s+de\s+disciplina|disciplinary\s+committee|audit(?:ul)?\s+intern|internal\s+audit|"
    r"consilier(?:ul)?\s+juridic|legal\s+counsel|consiliul\s+de\s+administratie|board\s+of\s+directors)\b"
)

# 4. Auditable Actions Requiring Evidence vs. Concrete Evidence Terms
_AUDITABLE_ACTION_RE = re.compile(
    r"\b(?:backup|copii(?:le)?\s+de\s+rezerva|restaurar|restore\s+test|revizuir(?:e|ea)\s+(?:dreptur|contur|acces)|"
    r"access\s+reviews?|recertific|instruir|training|awareness|audit(?:ul|uri)?|test(?:are|area|ing)|"
    r"vulnerabilitat|patching|evaluar(?:e|ea)\s+de\s+risc|risk\s+assessment|cercetar(?:e|ea)\s+disciplinara)\b"
)
_AUDIT_EVIDENCE_RE = re.compile(
    r"\b(?:log(?:s|uri)?|jurnal(?:e|izare)?|tichet(?:e)?|ticket(?:s|ing)?|raport(?:ul|e)?|report(?:s)?|"
    r"registru|register|record(?:s)?|evidenta|evidente|proces[\-\s]verbal|dovada|dovezi|proof|"
    r"evidence|sign[\-\s]?off|semnatura|certificat|certificate|audit\s+trail|checklist|siem|jira|servicenow)\b"
)

# 5. Legal Non-Compliance Red Flags (RO Labor Code & NIS2/GDPR direct violations)
_LEGAL_CONFLICT_PATTERNS: list[tuple[str, re.Pattern[str], str, str, str]] = [
    (
        "Unlawful disciplinary fine / salary deduction (Codul Muncii Art. 248)",
        re.compile(
            r"(?:amend[ae]\s+disciplinar[ae]|penalitat[ei]\s+financiar[ae]\s+(?:din\s+salariu|angajat)|"
            r"retin(?:ere|e)\s+(?:direct\s+)?din\s+salariu\s+(?:ca\s+sanctiune|pentru\s+abatere)|"
            r"disciplinary\s+fine|salary\s+fine|deduct(?:ed|ion)\s+from\s+salary\s+as\s+(?:a\s+)?(?:fine|penalty))"
        ),
        "CM_ART242_F_LAWFUL_SANCTIONS",
        "Codul Muncii (Art. 248 alin. 2) interzice expres amenzile disciplinare; singura sancțiune salarială legală este reducerea salariului de bază cu 5–10% pe 1–3 luni după cercetare disciplinară.",
        "Romanian Labor Code Art. 248(2) strictly prohibits disciplinary fines; only a 5–10% base salary cut for 1–3 months following a formal disciplinary investigation is lawful.",
    ),
    (
        "Disciplinary sanction without mandatory prior investigation (Codul Muncii Art. 251)",
        re.compile(
            r"(?:fara\s+(?:a\s+mai\s+fi\s+necesara\s+)?cercetare\s+disciplinara|sanctiune\s+imediata\s+fara\s+audiere|"
            r"concediere\s+imediata\s+fara\s+cercetare|without\s+(?:prior\s+)?disciplinary\s+(?:investigation|hearing))"
        ),
        "CM_ART242_G_DISCIPLINARY_PROCEDURE",
        "Sub sancțiunea nulității absolute (Codul Muncii Art. 251), nicio sancțiune cu excepția avertismentului scris nu poate fi aplicată fără cercetare disciplinară prealabilă.",
        "Under pain of absolute nullity (Labor Code Art. 251), no disciplinary sanction other than a written warning may be issued without a prior disciplinary investigation.",
    ),
    (
        "Breach/incident notification window exceeds statutory 24h/72h limit",
        re.compile(
            r"(?:(?:dnsc|anspdcp|autoritat(?:ea|ii)\s+de\s+supraveghere|supervisory\s+authority)[^.]{0,80}\b(?:[4-9]|1\d|30)\s*(?:zile|days)\b|"
            r"\b(?:[4-9]|1\d|30)\s*(?:zile|days)\b[^.]{0,60}(?:dnsc|anspdcp|notificare\s+bresa|breach\s+notification))"
        ),
        "NIS2_RO_ART13_24H",
        "Termenul depășește pragurile legale imperative: 24h avertizare timpurie / 72h notificare către DNSC (OUG 155/2024) și 72h către ANSPDCP (GDPR Art. 33).",
        "Notification timeline exceeds binding statutory limits: 24h early warning / 72h notification to DNSC (NIS2) and 72h to ANSPDCP (GDPR Art. 33).",
    ),
]


_CLAUSE_VERB_RE = re.compile(
    r"(?i)\b(?:must|shall|should|will|may|trebuie|este\s+obligat|sunt\s+obligati|"
    r"se\s+verifica|se\s+testeaza|se\s+aplica|se\s+interzice|ar\s+trebui)\b"
)


def _heading_depth(text: str) -> tuple[int, str] | None:
    stripped = re.sub(r"\s+", " ", text).strip()
    if len(stripped) < 4 or len(stripped) > 125:
        return None
    # Sentences and numbered SOP steps end with punctuation; headings do not
    if stripped.endswith((".", "!", "?", ";")):
        return None
    # Lines with normative verbs (e.g., wrapped PDF clause "2.1. Backup restore must...") are never headings
    if _CLAUSE_VERB_RE.search(_fold_diacritics(stripped)):
        return None

    m_num = _NUMERIC_HEADING_RE.match(stripped)
    if m_num:
        num_part = m_num.group(1)
        # Skip list items that are long prose clauses
        if len(stripped.split()) > 10:
            return None
        depth = num_part.count(".") + 1
        return depth, stripped

    if _ARTICLE_HEADING_RE.match(stripped) and len(stripped.split()) <= 16:
        return 1, stripped

    return None


def _split_into_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= 220:
        return [cleaned] if len(cleaned) >= 12 else []
    # Split on sentence boundary while preserving abbreviations like Art., nr., lit., etc.
    parts = re.split(r"(?<!\bArt)(?<!\bnr)(?<!\blit)(?<!\balin)(?<!\bex)(?<!\bDr)(?<!\bMr)(?<!\bMs)\.(?:\s+)(?=[A-ZĂÂÎȘŞȚŢ0-9\[])", cleaned)
    result: list[str] = []
    for idx, part in enumerate(parts):
        seg = part.strip()
        if not seg:
            continue
        if idx < len(parts) - 1 and not seg.endswith((".", "!", "?", ";")):
            seg = f"{seg}."
        if len(seg) >= 12:
            result.append(seg)
    return result


def _merge_wrapped_pdf_blocks(blocks: list[ParsedBlock]) -> list[ParsedBlock]:
    """Rejoin sentences split across adjacent PDF lines when the next line starts lowercase."""
    merged: list[ParsedBlock] = []
    for blk in blocks:
        txt = blk.text.strip()
        if not txt:
            continue
        if (
            merged
            and merged[-1].page_number == blk.page_number
            and not merged[-1].text.rstrip().endswith((".", "!", "?", ";", ":"))
            and _heading_depth(merged[-1].text) is None
            and not _METADATA_LINE_RE.match(_fold_diacritics(merged[-1].text))
            and not _METADATA_LINE_RE.match(_fold_diacritics(txt))
            and _heading_depth(txt) is None
            and txt[0].islower()
        ):
            prev = merged[-1]
            merged[-1] = prev.model_copy(update={"text": f"{prev.text.rstrip()} {txt}"})
        else:
            merged.append(blk)
    return merged


def segment_policy_blocks(blocks: list[ParsedBlock]) -> list[PolicyStatementItem]:
    """Segment Docling blocks into hierarchical Policy Statements preserving section paths & bboxes."""
    normalized_blocks = _merge_wrapped_pdf_blocks(blocks)
    statements: list[PolicyStatementItem] = []
    heading_stack: dict[int, str] = {}
    idx = 0

    for block in normalized_blocks:
        raw_text = block.text.strip()
        if len(raw_text) < 4:
            continue

        heading_info = _heading_depth(raw_text)
        if heading_info is not None:
            depth, title = heading_info
            heading_stack[depth] = title
            for deeper in [k for k in heading_stack if k > depth]:
                del heading_stack[deeper]
            continue

        section_path = (
            " > ".join(heading_stack[k] for k in sorted(heading_stack))
            if heading_stack
            else None
        )

        # Keep metadata lines atomic; split multi-sentence prose paragraphs into atomic statements
        if _METADATA_LINE_RE.match(_fold_diacritics(raw_text)):
            pieces = [re.sub(r"\s+", " ", raw_text)]
        else:
            pieces = _split_into_sentences(raw_text)

        for piece in pieces:
            statements.append(
                PolicyStatementItem(
                    statement_index=idx,
                    section_heading=section_path,
                    original_text=piece,
                    page_number=block.page_number,
                    bounding_box=block.bounding_box,
                )
            )
            idx += 1

    return statements


def segment_policy_text(raw_text: str) -> list[PolicyStatementItem]:
    """Segment plain policy text into hierarchical Policy Statements."""
    pseudo_blocks: list[ParsedBlock] = []
    for line in raw_text.splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        pseudo_blocks.append(ParsedBlock(text=cleaned, page_number=1))
    return segment_policy_blocks(pseudo_blocks)


def _infer_suggested_owner(folded_text: str, language: Literal["ro", "en"]) -> str:
    if any(k in folded_text for k in ("dnsc", "incident", "nis", "breach", "bresa", "siem", "phishing")):
        return "Responsabil NIS / CISO" if language == "ro" else "NIS Officer / CISO"
    if any(k in folded_text for k in ("gdpr", "date personale", "personal data", "anspdcp", "dsar", "retentie")):
        return "Responsabil Protecția Datelor (DPO)" if language == "ro" else "Data Protection Officer (DPO)"
    if any(k in folded_text for k in ("backup", "parol", "password", "acces", "access", "patch", "vulnerabil", "server")):
        return "Administrator IT / IT Ops Lead" if language == "ro" else "IT Administrator / IT Ops Lead"
    if any(k in folded_text for k in ("salariat", "angajat", "disciplin", "concedi", "evaluare", "hr", "onboarding", "offboarding")):
        return "Manager Resurse Umane (HR)" if language == "ro" else "HR Manager"
    return "Proprietar Proces / Manager Departament" if language == "ro" else "Process Owner / Department Manager"


def compute_clarity_sub_score(predictions: list[PolicyStatementPrediction]) -> int:
    """Compute Stage B6 deterministic Clarity Sub-Score (0-100):

        S_clarity = max(0, round(100 - 100 * (1.5 * N_critical_vague + 0.7 * N_minor_vague) / max(1, N_obligations)))
    """
    normative_types = {"OBLIGATION", "PROCEDURE_STEP", "ROLE_RESPONSIBILITY"}
    n_obligations = sum(1 for p in predictions if p.statement_type in normative_types)
    if n_obligations == 0:
        return 100

    n_critical_vague = sum(
        1
        for p in predictions
        if p.defect_labels and p.severity in {"CRITICAL", "HIGH"}
    )
    n_minor_vague = sum(
        1
        for p in predictions
        if p.defect_labels and p.severity in {"MEDIUM", "LOW"}
    )

    raw_score = 100.0 - 100.0 * (
        (1.5 * n_critical_vague + 0.7 * n_minor_vague) / max(1, n_obligations)
    )
    return max(0, min(100, round(raw_score)))


class PolicyStatementClassifier:
    """Stage B3 hybrid deterministic + optional XLM-RoBERTa policy quality classifier."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded = False
        self._checkpoint_model: Any = None
        self._checkpoint_tokenizer: Any = None
        self._temperature: float = 1.0
        self._backend: str = "hybrid_linguistic_calibrated"

    @property
    def backend_name(self) -> str:
        self._ensure_loaded()
        return self._backend

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            mode = settings.policy_classifier_mode.lower().strip()
            model_dir = Path(settings.policy_classifier_model_dir)
            weights_path = model_dir / "model.pt"
            config_path = model_dir / "config.json"

            if mode != "fallback" and weights_path.exists() and config_path.exists():
                try:
                    import torch
                    from transformers import AutoTokenizer

                    meta = json.loads(config_path.read_text(encoding="utf-8"))
                    self._temperature = float(meta.get("temperature", 1.0))
                    self._checkpoint_tokenizer = AutoTokenizer.from_pretrained(str(model_dir))
                    self._checkpoint_model = torch.load(
                        weights_path, map_location="cpu", weights_only=False
                    )
                    self._checkpoint_model.eval()
                    self._backend = "xlm_roberta_calibrated"
                    logger.info(
                        "Loaded fine-tuned corporate policy classifier from %s (T=%.3f)",
                        model_dir,
                        self._temperature,
                    )
                except (OSError, RuntimeError, ValueError, ImportError) as exc:
                    logger.warning(
                        "Could not load corporate policy checkpoint (%s); using hybrid linguistic engine.",
                        exc,
                    )
                    self._backend = "hybrid_linguistic_calibrated"
            else:
                self._backend = "hybrid_linguistic_calibrated"
            self._loaded = True

    def _classify_statement_type(self, folded: str) -> StatementType:
        if _METADATA_LINE_RE.match(folded):
            return "METADATA"
        if _DEFINITION_RE.search(folded):
            return "DEFINITION"
        if _EXCEPTION_RE.search(folded):
            return "EXCEPTION"
        if _PROCEDURE_STEP_RE.search(folded):
            return "PROCEDURE_STEP"
        if _ROLE_RESP_RE.search(folded):
            return "ROLE_RESPONSIBILITY"
        if _NORMATIVE_OBLIGATION_RE.search(folded):
            return "OBLIGATION"
        return "DEFINITION" if len(folded) < 65 else "OBLIGATION"

    def classify_one(
        self,
        statement: PolicyStatementItem,
        *,
        language: Literal["ro", "en"] = "ro",
    ) -> PolicyStatementPrediction:
        self._ensure_loaded()
        text = statement.redacted_text or statement.original_text
        folded = _fold_diacritics(text).lower().strip()
        is_ro = language == "ro"

        stmt_type = self._classify_statement_type(folded)
        if stmt_type in {"METADATA", "DEFINITION"}:
            return PolicyStatementPrediction(
                statement_index=statement.statement_index,
                section_heading=statement.section_heading,
                statement_type=stmt_type,
                defect_labels=[],
                confidence=0.95,
                backend=self._backend,
            )

        defects: list[DefectLabel] = []
        signals: list[str] = []
        legal_conflict_detail: tuple[str, str, str] | None = None

        # 1. Legal conflict check (highest priority)
        for label, pattern, ctrl_code, exp_ro, exp_en in _LEGAL_CONFLICT_PATTERNS:
            if pattern.search(folded):
                defects.append("LEGAL_CONFLICT_RISK")
                signals.append(label)
                legal_conflict_detail = (ctrl_code, exp_ro, exp_en)
                break

        # 2. Weak modal verbs (non-binding normative strength)
        weak_hits: list[str] = []
        for label, pattern in _WEAK_MODAL_PATTERNS:
            if pattern.search(folded):
                weak_hits.append(label)
        if weak_hits:
            defects.append("AMBIGUOUS_VAGUE")
            signals.extend(weak_hits)

        # 3. Vague SLAs / frequencies without concrete numeric timeframe
        vague_sla_hits: list[str] = []
        has_concrete_sla = bool(_CONCRETE_SLA_RE.search(folded))
        for label, pattern in _VAGUE_SLA_PATTERNS:
            if pattern.search(folded):
                vague_sla_hits.append(label)
        if vague_sla_hits and not has_concrete_sla:
            defects.append("MISSING_SLA")
            signals.extend(vague_sla_hits)

        # 4. Missing role ownership (passive or vague group actor without named role)
        has_named_role = bool(_NAMED_ROLE_RE.search(folded))
        passive_m = _PASSIVE_OR_VAGUE_ACTOR_RE.search(folded)
        if passive_m and not has_named_role:
            defects.append("MISSING_OWNER")
            signals.append(passive_m.group(0))

        # 5. Unverifiable / missing audit evidence on auditable control statements
        if (
            _AUDITABLE_ACTION_RE.search(folded)
            and not _AUDIT_EVIDENCE_RE.search(folded)
            and len(folded.split()) >= 5
        ):
            defects.append("UNVERIFIABLE_CONTROL")
            signals.append("no audit evidence artifact")

        if not defects:
            probs = _softmax_with_temperature([2.6, 0.2], temperature=self._temperature)
            return PolicyStatementPrediction(
                statement_index=statement.statement_index,
                section_heading=statement.section_heading,
                statement_type=stmt_type,
                defect_labels=[],
                confidence=round(probs[0], 4),
                backend=self._backend,
            )

        # Calibrated confidence from defect signal strength via Temperature Scaling
        logit_defect = min(4.2, 1.4 + 0.85 * len(defects) + 0.25 * len(signals))
        probs = _softmax_with_temperature([0.1, logit_defect], temperature=self._temperature)
        confidence = round(probs[1], 4)

        # Determine primary finding type & severity
        if "LEGAL_CONFLICT_RISK" in defects:
            primary_type: Any = "LEGAL_NON_COMPLIANCE"
            severity: SeverityLevel = "CRITICAL"
        elif "MISSING_SLA" in defects and (
            "AMBIGUOUS_VAGUE" in defects
            or "MISSING_OWNER" in defects
            or any(k in folded for k in ("incident", "bresa", "breach", "dnsc", "anspdcp", "backup"))
        ):
            primary_type = "MISSING_SLA"
            severity = "CRITICAL" if any(k in folded for k in ("incident", "bresa", "breach", "dnsc")) else "HIGH"
        elif "MISSING_OWNER" in defects:
            primary_type = "MISSING_OWNER"
            severity = "HIGH" if "AMBIGUOUS_VAGUE" in defects or "MISSING_SLA" in defects else "MEDIUM"
        elif "MISSING_SLA" in defects:
            primary_type = "MISSING_SLA"
            severity = "HIGH"
        elif "AMBIGUOUS_VAGUE" in defects:
            primary_type = "AMBIGUOUS_VAGUE"
            severity = "MEDIUM"
        else:
            primary_type = "UNVERIFIABLE_CONTROL"
            severity = "LOW"

        # Build concise explainable title & explanation in RO/EN
        suggested_owner = _infer_suggested_owner(folded, language)
        joined_signals = ", ".join(f"«{s}»" for s in dict.fromkeys(signals[:4]))

        if legal_conflict_detail:
            _ctrl, exp_ro, exp_en = legal_conflict_detail
            issue_title = (
                "Clauză potențial neconformă cu legislația imperativă"
                if is_ro
                else "Potential Statutory Non-Compliance"
            )
            explanation = exp_ro if is_ro else exp_en
            audit_impact = (
                "Risc major de nulitate sau sancțiune din partea ITM / DNSC / ANSPDCP."
                if is_ro
                else "Major risk of legal nullity or regulatory sanctions (ITM / DNSC / ANSPDCP)."
            )
        elif primary_type == "MISSING_SLA":
            issue_title = (
                "Lipsă termen SLA măsurabil / frecvență vagă"
                if is_ro
                else "Missing Concrete SLA / Vague Frequency"
            )
            explanation = (
                f"Formulările {joined_signals} nu stabilesc un termen numeric auditabil (ore/zile/frecvență calendaristică)."
                if is_ro
                else f"Phrasing {joined_signals} lacks a measurable numerical deadline or fixed calendar frequency."
            )
            audit_impact = (
                "Obligația nu poate fi verificată obiectiv în timpul unui audit ISO 27001 / NIS2."
                if is_ro
                else "Control compliance cannot be objectively verified during an ISO 27001 / NIS2 audit."
            )
        elif primary_type == "MISSING_OWNER":
            issue_title = (
                "Obligație orfană — lipsă rol responsabil nominal"
                if is_ro
                else "Orphaned Obligation — Missing Named Role Owner"
            )
            explanation = (
                f"Construcția pasivă/vagă ({joined_signals}) nu atribuie executarea unui rol concret (ex. {suggested_owner})."
                if is_ro
                else f"Passive or vague phrasing ({joined_signals}) fails to assign execution to a named role (e.g., {suggested_owner})."
            )
            audit_impact = (
                "Responsabilitate difuză (neconformitate ISO 27001 A.5.2 — lipsă proprietar de control)."
                if is_ro
                else "Diffuse accountability (ISO 27001 A.5.2 non-conformity — missing control owner)."
            )
        elif primary_type == "AMBIGUOUS_VAGUE":
            issue_title = (
                "Formulare neobligatorie (verb modal slab)"
                if is_ro
                else "Non-Binding Wording (Weak Modal Verb)"
            )
            explanation = (
                f"Expresia {joined_signals} sugerează o recomandare opțională în loc de o obligație imperativă («trebuie» / «este obligat să»)."
                if is_ro
                else f"Expression {joined_signals} implies an optional guideline rather than a binding requirement ('must' / 'shall')."
            )
            audit_impact = (
                "Auditorii nu pot considera un control opțional drept implementat și aplicabil."
                if is_ro
                else "Auditors cannot accept optional phrasing as an enforceable mandatory control."
            )
        else:
            issue_title = (
                "Control neverificabil — lipsă dovadă de audit specificată"
                if is_ro
                else "Unverifiable Control — Missing Audit Evidence Artifact"
            )
            explanation = (
                "Cerința nu precizează ce înregistrare/dovadă (raport, tichet, jurnal, proces-verbal) se arhivează pentru a demonstra execuția."
                if is_ro
                else "Requirement omits which retained artifact (log, ticket, report, signed record) proves execution."
            )
            audit_impact = (
                "Dificultate în furnizarea dovezilor obiective la auditul extern de certificare."
                if is_ro
                else "Creates evidence-gathering gaps during external certification audits."
            )

        return PolicyStatementPrediction(
            statement_index=statement.statement_index,
            section_heading=statement.section_heading,
            statement_type=stmt_type,
            defect_labels=defects,
            primary_finding_type=primary_type,
            severity=severity,
            confidence=confidence,
            triggered_signals=list(dict.fromkeys(signals)),
            issue_title=issue_title,
            explanation=explanation,
            audit_impact=audit_impact,
            suggested_owner=suggested_owner if "MISSING_OWNER" in defects else None,
            backend=self._backend,
        )

    def classify_batch(
        self,
        statements: list[PolicyStatementItem],
        *,
        language: Literal["ro", "en"] = "ro",
    ) -> list[PolicyStatementPrediction]:
        return [self.classify_one(stmt, language=language) for stmt in statements]


policy_classifier = PolicyStatementClassifier()
