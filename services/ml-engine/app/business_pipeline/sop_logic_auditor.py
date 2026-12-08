"""Stage B6: Operational Process & SOP Logic Auditor.

Executed automatically when `category` is `PROCEDURE_SOP` or `INCIDENT_RUNBOOK`
(or when `SOP_QUALITY` is among the target frameworks). Extracts sequential
process steps and validates execution resilience across four dimensions:
1. Trigger / Entry Criteria & Exit Criteria (Definition of Done)
2. Single Point of Failure / Missing Escalation Fallback
3. Missing Exception Handling / Failure & Rollback Paths
4. Unassigned Inter-Department Handoffs (missing ticketing channel or SLA)
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.business_pipeline.policy_classifier import PolicyStatementItem
from app.pipeline.classifier import _fold_diacritics


class SopStepSummary(BaseModel):
    step_order: int
    statement_index: int
    section_heading: str | None = None
    summary: str
    has_named_owner: bool
    has_sla: bool


class SopLogicIssue(BaseModel):
    code: str
    finding_type: Literal["BROKEN_PROCESS_STEP"] = "BROKEN_PROCESS_STEP"
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    issue_title: str
    explanation: str
    audit_impact: str
    suggested_rewrite: str
    cited_control_code: str


class SopFlowAuditResult(BaseModel):
    """Structured operational resilience audit persisted into `sopFlowAuditJson`."""

    step_count: int = 0
    extracted_steps: list[SopStepSummary] = Field(default_factory=list)
    has_entry_criteria: bool = False
    has_exit_criteria: bool = False
    has_escalation_fallback: bool = False
    has_exception_handling: bool = False
    has_inter_department_handoffs: bool = False
    has_defined_handoff_channel: bool = True
    procedural_score: int = Field(ge=0, le=100)
    issues: list[SopLogicIssue] = Field(default_factory=list)


_STEP_MARKER_RE = re.compile(
    r"(?:^\s*(?:pas(?:ul)?|step)\s*\d+|^\s*\d+[\.)]\s+|"
    r"\b(?:primul\s+pas|pasul\s+urmator|first\s+step|next\s+step|in\s+prima\s+etapa|etapa\s+\d+)\b)",
    re.IGNORECASE,
)

_ENTRY_CRITERIA_RE = re.compile(
    r"\b(?:criterii\s+de\s+intrare|declansator|eveniment\s+declansator|conditii\s+prealabile|"
    r"cand\s+se\s+declanseaza|procedura\s+incepe|trigger(?:ed\s+by|\s+event)?|entry\s+criteria|"
    r"preconditions?|prerequisites?|starts?\s+when|initiated\s+when)\b",
    re.IGNORECASE,
)

_EXIT_CRITERIA_RE = re.compile(
    r"\b(?:criterii\s+de\s+iesire|criterii\s+de\s+finalizare|inchidere(?:a)?\s+tichet|"
    r"confirmare(?:a)?\s+finalizarii|procedura\s+se\s+incheie|exit\s+criteria|"
    r"definition\s+of\s+done|done\s+when|completion\s+criteria|ticket\s+is\s+closed|closed\s+once)\b",
    re.IGNORECASE,
)

_ESCALATION_FALLBACK_RE = re.compile(
    r"\b(?:supleant|inlocuitor|loc[tț]iitor|escaladare|escalad(?:at|eaza)|daca\s+.*(?:indisponibil|concediu|nu\s+raspunde)|"
    r"deputy|backup\s+(?:owner|approver|lead|engineer|contact)|fallback|on[\-\s]?call|"
    r"escalat(?:e|ion)|if\s+.*(?:unavailable|unreachable|on\s+leave|absent|no\s+response))\b",
    re.IGNORECASE,
)

_EXCEPTION_HANDLING_RE = re.compile(
    r"\b(?:in\s+caz\s+de\s+esec|daca\s+.*(?:esueaza|nu\s+reuseste|respins|eroare)|"
    r"tratare(?:a)?\s+exceptiilor|plan\s+de\s+revenire|rollback|fallback\s+procedure|"
    r"if\s+.*(?:fails?|rejected|denied|error|unsuccessful)|exception\s+handling|"
    r"failure\s+path|abort|revert|remediat(?:e|ion)\s+step)\b",
    re.IGNORECASE,
)

_HANDOFF_DEPARTMENTS = {
    "hr": re.compile(r"\b(?:hr|resurse\s+umane|human\s+resources|people\s+ops)\b"),
    "it": re.compile(r"\b(?:it|sysadmin|administrator\s+it|service\s+desk|helpdesk|devops)\b"),
    "security": re.compile(r"\b(?:ciso|soc|securitate|security\s+team|infosec|nis)\b"),
    "legal": re.compile(r"\b(?:juridic|legal|dpo|compliance|conformitate)\b"),
    "finance": re.compile(r"\b(?:financiar|finance|contabilitate|accounting|payroll|procurement)\b"),
}

_HANDOFF_CHANNEL_SLA_RE = re.compile(
    r"\b(?:jira|servicenow|zendesk|freshservice|sistem(?:ul)?\s+de\s+tichete|ticketing\s+system|"
    r"tichet(?:ul)?|ticket\s+id|formular\s+standard|workflow\s+portal|handoff\s+sla|"
    r"confirmare\s+de\s+preluare)\b",
    re.IGNORECASE,
)

_ROLE_IN_STEP_RE = re.compile(
    r"\b(?:ciso|dpo|hr|it\s+admin|administrator\s+it|manager|director|lead|owner|analyst|engineer|"
    r"responsabil|echipa\s+soc|service\s+desk|helpdesk|operator|approver|aprobator)\b",
    re.IGNORECASE,
)

_SLA_IN_STEP_RE = re.compile(
    r"\b(?:\d+\s*(?:min|minute|ore|ora|hours?|h|zile|days?)|24h|72h|same\s+day|in\s+aceeasi\s+zi)\b",
    re.IGNORECASE,
)


def audit_sop_logic(
    *,
    statements: list[PolicyStatementItem],
    language: Literal["ro", "en"] = "ro",
) -> SopFlowAuditResult:
    """Validate procedural resilience of an SOP or Incident Runbook."""
    is_ro = language == "ro"
    folded_parts = [
        _fold_diacritics(
            f"{s.section_heading or ''} {s.redacted_text or s.original_text}"
        ).lower()
        for s in statements
    ]
    full_folded = "\n".join(folded_parts)

    # Extract sequential steps
    steps: list[SopStepSummary] = []
    for stmt, folded in zip(statements, folded_parts, strict=True):
        raw = (stmt.redacted_text or stmt.original_text).strip()
        if _STEP_MARKER_RE.search(folded) or (
            stmt.section_heading
            and any(
                k in _fold_diacritics(stmt.section_heading).lower()
                for k in ("pas", "step", "procedur", "workflow", "etap", "execut", "runbook")
            )
            and len(raw) >= 20
        ):
            steps.append(
                SopStepSummary(
                    step_order=len(steps) + 1,
                    statement_index=stmt.statement_index,
                    section_heading=stmt.section_heading,
                    summary=raw[:180],
                    has_named_owner=bool(_ROLE_IN_STEP_RE.search(folded)),
                    has_sla=bool(_SLA_IN_STEP_RE.search(folded)),
                )
            )

    has_entry = bool(_ENTRY_CRITERIA_RE.search(full_folded))
    has_exit = bool(_EXIT_CRITERIA_RE.search(full_folded))
    has_escalation = bool(_ESCALATION_FALLBACK_RE.search(full_folded))
    has_exceptions = bool(_EXCEPTION_HANDLING_RE.search(full_folded))

    # Detect multi-department handoffs (2+ distinct departments referenced)
    involved_depts = [
        dept for dept, rx in _HANDOFF_DEPARTMENTS.items() if rx.search(full_folded)
    ]
    has_handoffs = len(involved_depts) >= 2
    has_handoff_channel = (
        True if not has_handoffs else bool(_HANDOFF_CHANNEL_SLA_RE.search(full_folded))
    )

    issues: list[SopLogicIssue] = []

    if not has_entry:
        issues.append(
            SopLogicIssue(
                code="SOP_MISSING_ENTRY_CRITERIA",
                severity="HIGH",
                issue_title=(
                    "Lipsă criterii de declanșare / intrare în procedură"
                    if is_ro
                    else "Missing Process Trigger / Entry Criteria"
                ),
                explanation=(
                    "Procedura nu precizează clar evenimentul declanșator și condițiile/input-urile necesare înainte de începerea pasului 1."
                    if is_ro
                    else "The SOP does not explicitly define what event triggers the workflow or what preconditions/inputs are required before Step 1."
                ),
                audit_impact=(
                    "Execuție inconsistentă între echipe și risc de inițiere incompletă a fluxului operațional."
                    if is_ro
                    else "Leads to inconsistent execution and incomplete process initiation across operators."
                ),
                suggested_rewrite=(
                    "Adăugați secțiunea «Criterii de intrare / Declanșator»: Procedura se declanșează la înregistrarea unui tichet aprobat în [Sistem Tichete] conținând [Date Obligatorii]."
                    if is_ro
                    else "Add an 'Entry Criteria / Trigger' section: This SOP is triggered when an approved request ticket is logged in [Ticketing System] containing [Required Inputs]."
                ),
                cited_control_code="SOP_QUAL_01_TRIGGER_ENTRY",
            )
        )

    if not has_exit:
        issues.append(
            SopLogicIssue(
                code="SOP_MISSING_EXIT_CRITERIA",
                severity="MEDIUM",
                issue_title=(
                    "Lipsă criterii de finalizare (Definition of Done)"
                    if is_ro
                    else "Missing Exit Criteria / Definition of Done"
                ),
                explanation=(
                    "Procedura nu definește explicit starea finală verificabilă care confirmă închiderea corectă a procesului."
                    if is_ro
                    else "The SOP omits verifiable completion criteria ('Definition of Done') confirming successful closure."
                ),
                audit_impact=(
                    "Tichetele și sarcinile pot rămâne neconfirmate sau închise prematur fără dovadă de finalizare."
                    if is_ro
                    else "Tasks may remain unverified or close prematurely without auditable completion sign-off."
                ),
                suggested_rewrite=(
                    "Adăugați secțiunea «Criterii de finalizare»: Procesul este considerat încheiat după verificarea [Rezultat], atașarea dovezii în tichet și confirmarea scrisă către solicitant."
                    if is_ro
                    else "Add an 'Exit Criteria / Definition of Done' section: The process is complete once [Outcome] is verified, audit evidence is attached to the ticket, and the requester is notified."
                ),
                cited_control_code="SOP_QUAL_02_EXIT_DOD",
            )
        )

    if not has_escalation:
        issues.append(
            SopLogicIssue(
                code="SOP_SINGLE_POINT_OF_FAILURE",
                severity="CRITICAL",
                issue_title=(
                    "Punct unic de eșec — lipsă supleant și cale de escaladare"
                    if is_ro
                    else "Single Point of Failure — Missing Escalation / Backup Owner"
                ),
                explanation=(
                    "Procedura nu definește un rol înlocuitor (deputy/backup) sau o cale de escaladare în cazul în care responsabilul principal sau aprobatorul este indisponibil ori în concediu."
                    if is_ro
                    else "The SOP defines no deputy/backup owner or escalation path if the primary approver or operator is unreachable or on leave."
                ),
                audit_impact=(
                    "Blocaj operațional sau depășirea SLA-urilor critice în incidente, aprobări sau offboarding."
                    if is_ro
                    else "Creates operational bottlenecks and SLA breaches during incidents, urgent approvals, or offboarding."
                ),
                suggested_rewrite=(
                    "Adăugați regula de escaladare: «Dacă [Rol Principal] nu confirmă în [2 ore / 1 zi lucrătoare], sarcina escaladează automat către [Rol Supleant / Manager Direct].»"
                    if is_ro
                    else "Add an Escalation Rule: 'If [Primary Role] does not respond within [2 hours / 1 business day], escalate immediately to [Backup Role / Department Head].'"
                ),
                cited_control_code="SOP_QUAL_04_ESCALATION_FALLBACK",
            )
        )

    if not has_exceptions:
        issues.append(
            SopLogicIssue(
                code="SOP_MISSING_EXCEPTION_HANDLING",
                severity="HIGH",
                issue_title=(
                    "Lipsă tratare excepții, cazuri de eșec și plan de revenire (Rollback)"
                    if is_ro
                    else "Missing Exception Handling, Failure Path & Rollback"
                ),
                explanation=(
                    "Procedura descrie doar scenariul ideal (happy path), fără pași concreți pentru situația în care o verificare, o restaurare sau o aprobare eșuează."
                    if is_ro
                    else "The SOP documents only the linear happy path and omits explicit steps when a verification, restore, deployment, or approval fails."
                ),
                audit_impact=(
                    "Operatorii improvizează în caz de eroare, crescând riscul de întreruperi prelungite sau pierderi de date."
                    if is_ro
                    else "Forces ad-hoc improvisation during failures, raising downtime and data-integrity risk."
                ),
                suggested_rewrite=(
                    "Adăugați secțiunea «Tratarea excepțiilor & Rollback»: «Dacă pasul de verificare eșuează, opriți execuția, executați revenirea la starea anterioară (rollback) și deschideți incident prioritate P1 către [Rol].»"
                    if is_ro
                    else "Add an 'Exception Handling & Rollback' section: 'If verification fails, halt execution, execute rollback steps, and open a P1 incident assigned to [Role] within [SLA].'"
                ),
                cited_control_code="SOP_QUAL_06_EXCEPTION_HANDLING",
            )
        )

    if has_handoffs and not has_handoff_channel:
        dept_list = ", ".join(d.upper() for d in involved_depts)
        issues.append(
            SopLogicIssue(
                code="SOP_UNASSIGNED_HANDOFF",
                severity="HIGH",
                issue_title=(
                    f"Predare inter-departamentală fără canal oficial/SLA ({dept_list})"
                    if is_ro
                    else f"Unassigned Inter-Department Handoff ({dept_list})"
                ),
                explanation=(
                    f"Procedura implică tranziții între departamente ({dept_list}), dar nu specifică un sistem oficial de tichete (ex. Jira/ServiceNow) sau un SLA de preluare."
                    if is_ro
                    else f"Workflow crosses multiple departments ({dept_list}) without specifying an official ticketing channel (e.g., Jira/ServiceNow) or handoff pickup SLA."
                ),
                audit_impact=(
                    "Risc ridicat de pierdere a solicitărilor între echipe (ex. conturi neînchise la offboarding HR → IT)."
                    if is_ro
                    else "High risk of dropped handoffs across teams (e.g., orphaned accounts during HR -> IT offboarding)."
                ),
                suggested_rewrite=(
                    "Specificați explicit canalul de predare: «[Departament A] deschide tichet în [Jira/ServiceNow] către [Departament B], care confirmă preluarea în maximum [4 ore].»"
                    if is_ro
                    else "Define the handoff protocol explicitly: '[Department A] opens a [Jira/ServiceNow] ticket assigned to [Department B], with mandatory acknowledgment within [4 hours].'"
                ),
                cited_control_code="SOP_QUAL_07_HANDOFFS",
            )
        )

    # Deterministic procedural resilience score (5 weighted pillars)
    score_checks = [
        (has_entry, 20),
        (has_exit, 15),
        (has_escalation, 25),
        (has_exceptions, 25),
        (has_handoff_channel, 15),
    ]
    procedural_score = sum(weight for passed, weight in score_checks if passed)

    return SopFlowAuditResult(
        step_count=len(steps),
        extracted_steps=steps[:25],
        has_entry_criteria=has_entry,
        has_exit_criteria=has_exit,
        has_escalation_fallback=has_escalation,
        has_exception_handling=has_exceptions,
        has_inter_department_handoffs=has_handoffs,
        has_defined_handoff_channel=has_handoff_channel,
        procedural_score=procedural_score,
        issues=issues,
    )
