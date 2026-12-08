"""Stage B6: Corporate Policy Synthesizer, Redline Drafter & Deterministic Readiness Score.

Provider-agnostic LLM synthesis (Gemini / OpenAI / Ollama / grounded offline
fallback) with strict JSON schemas, zero invented control IDs, and the exact
deterministic 4-part Audit Readiness Score formula from BUSINESS_MODE_SPEC.md:

    ReadinessScore = round(
        0.45 * S_compliance + 0.25 * S_clarity + 0.15 * S_consistency + 0.15 * S_governance
    )
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from app.business_pipeline.gap_mapper import (
    ControlAssessmentItem,
    LoadedComplianceControl,
)
from app.business_pipeline.metadata_extractor import PolicyMetadata
from app.business_pipeline.policy_classifier import (
    PolicyStatementItem,
    PolicyStatementPrediction,
)
from app.business_pipeline.sop_logic_auditor import SopFlowAuditResult
from app.core.config import settings

logger = logging.getLogger("clauzaguard.business.policy_synthesizer")

BUSINESS_DISCLAIMER_RO = (
    "Notă: ClauzaGuard Business oferă pre-audit automatizat asistat de AI pentru "
    "identificarea lacunelor și inconsistențelor documentare; nu înlocuiește un "
    "audit oficial de certificare ISO/DNSC sau consultanța juridică de specialitate."
)
BUSINESS_DISCLAIMER_EN = (
    "Note: ClauzaGuard Business provides AI-assisted automated pre-audits to surface "
    "documentation gaps and inconsistencies; it does not replace an official ISO/DNSC "
    "certification audit or qualified legal counsel."
)

RemediationEffort = Literal["QUICK_WIN", "MODERATE", "STRUCTURAL"]


class RedlineSynthesisOutput(BaseModel):
    suggested_rewrite: str
    suggested_owner: str | None = None
    remediation_effort: RemediationEffort = "QUICK_WIN"
    cited_control_code: str | None = None
    provider_used: str = "offline_grounded"


class MissingControlDraftOutput(BaseModel):
    control_code: str
    framework: str
    statutory_reference: str
    section_title: str
    drafted_clause: str
    disclaimer: str
    provider_used: str = "offline_grounded"


def compute_consistency_sub_score(
    *,
    high_contradictions: int = 0,
    medium_contradictions: int = 0,
) -> int:
    """Compute Stage B6 deterministic Consistency Sub-Score (0-100):
    S_consistency = max(0, 100 - 20 * N_high - 8 * N_medium).
    """
    return max(0, min(100, 100 - 20 * high_contradictions - 8 * medium_contradictions))


def compute_readiness_score(
    *,
    compliance_sub_score: int,
    clarity_sub_score: int,
    consistency_sub_score: int,
    governance_sub_score: int,
) -> int:
    """Compute Stage B6 deterministic 4-part Audit Readiness Score (0-100, higher is better)."""
    weighted = (
        0.45 * compliance_sub_score
        + 0.25 * clarity_sub_score
        + 0.15 * consistency_sub_score
        + 0.15 * governance_sub_score
    )
    return max(0, min(100, round(weighted)))


def verify_control_code(
    candidate_code: str | None,
    valid_codes: set[str],
    fallback_code: str | None = None,
) -> str | None:
    """Guarantee ZERO invented control codes survive LLM output."""
    if candidate_code:
        cleaned = candidate_code.strip().upper()
        if cleaned in valid_codes:
            return cleaned
    if fallback_code and fallback_code.strip().upper() in valid_codes:
        return fallback_code.strip().upper()
    return None


def _infer_effort(pred: PolicyStatementPrediction) -> RemediationEffort:
    if pred.primary_finding_type in {"LEGAL_NON_COMPLIANCE", "BROKEN_PROCESS_STEP"}:
        return "STRUCTURAL"
    if len(pred.defect_labels) >= 3 or pred.severity == "CRITICAL":
        return "MODERATE"
    return "QUICK_WIN"


def _offline_redline_rewrite(
    statement: PolicyStatementItem,
    pred: PolicyStatementPrediction,
    language: Literal["ro", "en"],
) -> RedlineSynthesisOutput:
    """Deterministic, high-signal audit-ready rewrite preserving sentence intent."""
    text = (statement.redacted_text or statement.original_text).strip()
    owner = pred.suggested_owner or (
        "Responsabilul NIS / CISO" if language == "ro" else "NIS Officer / CISO"
    )
    effort = _infer_effort(pred)

    if pred.primary_finding_type == "LEGAL_NON_COMPLIANCE":
        if language == "ro":
            rewrite = (
                "Orice sancțiune disciplinară se aplică exclusiv din lista limitativă prevăzută de "
                "Codul Muncii Art. 248 (fără amenzi disciplinare) și numai după parcurgerea cercetării "
                "disciplinare prealabile obligatorii (Art. 251–252), cu convocare scrisă și decizie motivată "
                "în termen de 30 de zile calendaristice."
                if any(k in text.lower() for k in ("salariu", "amend", "disciplin"))
                else "Incidentele semnificative trebuie raportate de către Responsabilul NIS / CISO către DNSC "
                "prin avertizare timpurie în maximum 24 de ore și notificare oficială în 72 de ore "
                "(OUG 155/2024 Art. 13), respectiv către ANSPDCP în 72 de ore pentru breșe GDPR (Art. 33)."
            )
        else:
            rewrite = (
                "Disciplinary sanctions must strictly follow statutory Labor Code Art. 248 (no salary fines) "
                "and require a formal prior disciplinary investigation with written summons and right to defense."
                if any(k in text.lower() for k in ("salary", "fine", "disciplin"))
                else "The NIS Officer / CISO must submit an early warning to DNSC within 24 hours and a formal "
                "incident notification within 72 hours (GEO 155/2024 Art. 13), and notify ANSPDCP within 72 hours "
                "for personal data breaches (GDPR Art. 33)."
            )
        return RedlineSynthesisOutput(
            suggested_rewrite=rewrite,
            suggested_owner=owner,
            remediation_effort="STRUCTURAL",
            provider_used="offline_grounded",
        )

    rewritten = text
    if language == "ro":
        # Upgrade weak modals to binding wording
        rewritten = re.sub(r"(?i)\bar\s+trebui\s+s[ăa]\b", "trebuie să", rewritten)
        rewritten = re.sub(r"(?i)\bar\s+trebui\b", "trebuie", rewritten)
        rewritten = re.sub(r"(?i)\bse\s+recomand[ăa]\b", "este obligatoriu", rewritten)
        rewritten = re.sub(r"(?i)\bdup[ăa]\s+caz\b", "în toate situațiile aplicabile", rewritten)
        # Upgrade vague SLAs to concrete audit-ready thresholds
        rewritten = re.sub(r"(?i)\bprompt(?:[ăae])?\b", "în maximum 2 ore de la detectare", rewritten)
        rewritten = re.sub(r"(?i)\bperiodic(?:[ăae])?\b", "trimestrial (la fiecare 90 de zile)", rewritten)
        rewritten = re.sub(r"(?i)\b(?:regulat|[îi]n\s+mod\s+regulat)\b", "trimestrial", rewritten)
        rewritten = re.sub(r"(?i)\b(?:[îi]n\s+cel\s+mai\s+scurt\s+timp|c[âa]t\s+mai\s+cur[âa]nd|[îi]n\s+timp\s+util)\b", "în maximum 4 ore", rewritten)
        rewritten = re.sub(r"(?i)\bechipa\s+relevant[ăa]\b", owner, rewritten)
        rewritten = re.sub(r"(?i)\bechipei\s+relevante\b", owner, rewritten)
        if "MISSING_OWNER" in pred.defect_labels and owner.lower() not in rewritten.lower():
            rewritten = f"{owner} este responsabil să asigure că {rewritten[0].lower() + rewritten[1:]}"
        if "UNVERIFIABLE_CONTROL" in pred.defect_labels:
            rewritten = rewritten.rstrip(".") + ", cu arhivarea dovezilor (raport/tichet semnat) în registrul de audit timp de minimum 12 luni."
    else:
        rewritten = re.sub(r"(?i)\bshould\b", "must", rewritten)
        rewritten = re.sub(r"(?i)\bmay\b(?!\s+not\b)", "must", rewritten)
        rewritten = re.sub(r"(?i)\b(?:is|are)\s+recommended\b", "is mandatory", rewritten)
        rewritten = re.sub(r"(?i)\bpromptly\b", "within 2 hours of detection", rewritten)
        rewritten = re.sub(r"(?i)\b(?:periodically|regularly)\b", "quarterly (every 90 days)", rewritten)
        rewritten = re.sub(r"(?i)\b(?:as\s+soon\s+as\s+possible|asap|timely|in\s+a\s+timely\s+manner)\b", "within 4 hours", rewritten)
        rewritten = re.sub(r"(?i)\bthe\s+relevant\s+team\b", owner, rewritten)
        if "MISSING_OWNER" in pred.defect_labels and owner.lower() not in rewritten.lower():
            rewritten = f"{owner} must ensure that {rewritten[0].lower() + rewritten[1:]}"
        if "UNVERIFIABLE_CONTROL" in pred.defect_labels:
            rewritten = rewritten.rstrip(".") + ", with verifiable audit records (ticket/report) retained for at least 12 months."

    return RedlineSynthesisOutput(
        suggested_rewrite=rewritten,
        suggested_owner=owner,
        remediation_effort=effort,
        provider_used="offline_grounded",
    )


def build_grounded_control_clause(
    control: LoadedComplianceControl,
    *,
    language: Literal["ro", "en"],
    industry: str | None = None,
    numbering_prefix: str | None = None,
) -> MissingControlDraftOutput:
    """Build a crisp, insert-ready bilingual boilerplate clause grounded strictly in the control."""
    is_ro = language == "ro"
    title_parts = control.title.split(" / ")
    localized_title = title_parts[0] if is_ro else title_parts[-1]
    prefix = f"{numbering_prefix.strip()} " if numbering_prefix and numbering_prefix.strip() else ""
    section_title = f"{prefix}{localized_title}"

    req_parts = control.requirement_text.split(" / ")
    localized_req = req_parts[0] if is_ro else req_parts[-1]

    criteria_lines: list[str] = []
    for idx, crit in enumerate(control.mandatory_criteria, start=1):
        c_parts = crit.split(" | ")
        c_text = c_parts[0] if is_ro else c_parts[-1]
        criteria_lines.append(f"  {idx}. {c_text}.")

    industry_note = (
        f" (adaptat pentru sectorul {industry})"
        if is_ro and industry
        else f" (tailored for the {industry} sector)"
        if (not is_ro and industry)
        else ""
    )

    if is_ro:
        body = (
            f"{section_title}\n"
            f"Referință normativă: {control.statutory_reference} ({control.control_code}){industry_note}.\n\n"
            f"Obligație obligatorie: {localized_req}\n\n"
            f"Cerințe operaționale și dovezi de audit:\n"
            + "\n".join(criteria_lines)
            + "\n\n"
            "Responsabil implementare: [Introduceți Rol — ex. Responsabil NIS / CISO / DPO / Manager HR]. "
            "Dovezile executării (rapoarte, tichete, jurnale) se arhivează și se revizuiesc cel puțin anual."
        )
        disclaimer = BUSINESS_DISCLAIMER_RO
    else:
        body = (
            f"{section_title}\n"
            f"Statutory / Standard Reference: {control.statutory_reference} ({control.control_code}){industry_note}.\n\n"
            f"Binding Requirement: {localized_req}\n\n"
            f"Mandatory Operational Controls & Audit Evidence:\n"
            + "\n".join(criteria_lines)
            + "\n\n"
            "Accountable Owner: [Insert Role — e.g., NIS Officer / CISO / DPO / HR Manager]. "
            "Verifiable execution records (logs, tickets, signed reports) must be retained and reviewed at least annually."
        )
        disclaimer = BUSINESS_DISCLAIMER_EN

    return MissingControlDraftOutput(
        control_code=control.control_code,
        framework=control.framework,
        statutory_reference=control.statutory_reference,
        section_title=section_title,
        drafted_clause=body,
        disclaimer=disclaimer,
        provider_used="offline_grounded",
    )


_REDLINE_JSON_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "suggested_rewrite": {"type": "STRING"},
        "suggested_owner": {"type": "STRING"},
        "remediation_effort": {
            "type": "STRING",
            "enum": ["QUICK_WIN", "MODERATE", "STRUCTURAL"],
        },
        "cited_control_code": {"type": "STRING"},
    },
    "required": ["suggested_rewrite", "suggested_owner", "remediation_effort"],
}

_DRAFT_CONTROL_JSON_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "section_title": {"type": "STRING"},
        "drafted_clause": {"type": "STRING"},
    },
    "required": ["section_title", "drafted_clause"],
}


class PolicySynthesizer:
    """Provider-agnostic corporate policy redline & boilerplate synthesizer."""

    def active_provider(self) -> str:
        provider = settings.llm_provider.lower().strip()
        if provider == "gemini" and settings.gemini_api_key.strip():
            return "gemini"
        if provider == "openai" and settings.openai_api_key.strip():
            return "openai"
        if provider == "ollama":
            return "ollama"
        return "offline_grounded"

    async def _call_llm_json(
        self,
        prompt: str,
        json_schema: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        provider = self.active_provider()
        if provider == "offline_grounded":
            return None, "offline_grounded"

        try:
            async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
                if provider == "gemini":
                    api_key = settings.gemini_api_key.strip()
                    candidate_models = list(
                        dict.fromkeys(
                            [
                                settings.gemini_model,
                                "gemini-3.5-flash",
                                "gemini-3.5-flash-lite",
                                "gemini-flash-latest",
                            ]
                        )
                    )
                    payload = {
                        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.15,
                            "responseMimeType": "application/json",
                            "responseSchema": json_schema,
                        },
                    }
                    last_exc: Exception | None = None
                    for model_id in candidate_models:
                        url = (
                            f"https://generativelanguage.googleapis.com/v1beta/models/"
                            f"{model_id}:generateContent"
                        )
                        try:
                            resp = await client.post(
                                url,
                                headers={
                                    "x-goog-api-key": api_key,
                                    "Content-Type": "application/json",
                                },
                                json=payload,
                            )
                            if resp.status_code in {404, 429, 503}:
                                continue
                            resp.raise_for_status()
                            data = resp.json()
                            text = data["candidates"][0]["content"]["parts"][0]["text"]
                            return json.loads(text), f"gemini:{model_id}"
                        except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError) as exc:
                            last_exc = exc
                            continue
                    if last_exc:
                        raise last_exc

                if provider == "openai":
                    resp = await client.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {settings.openai_api_key.strip()}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": settings.openai_model,
                            "temperature": 0.15,
                            "response_format": {"type": "json_object"},
                            "messages": [{"role": "user", "content": prompt}],
                        },
                    )
                    resp.raise_for_status()
                    content = resp.json()["choices"][0]["message"]["content"]
                    return json.loads(content), f"openai:{settings.openai_model}"

                if provider == "ollama":
                    resp = await client.post(
                        f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                        json={
                            "model": settings.ollama_model,
                            "stream": False,
                            "format": "json",
                            "messages": [{"role": "user", "content": prompt}],
                        },
                    )
                    resp.raise_for_status()
                    content = resp.json()["message"]["content"]
                    return json.loads(content), f"ollama:{settings.ollama_model}"
        except (httpx.HTTPError, KeyError, IndexError, ValueError, json.JSONDecodeError) as exc:
            logger.warning(
                "Business LLM synthesis fallback to offline_grounded (%s: %s)",
                provider,
                exc,
            )

        return None, "offline_grounded"

    async def synthesize_redline(
        self,
        *,
        statement: PolicyStatementItem,
        prediction: PolicyStatementPrediction,
        valid_control_codes: set[str],
        language: Literal["ro", "en"] = "ro",
        fallback_control_code: str | None = None,
    ) -> RedlineSynthesisOutput:
        offline = _offline_redline_rewrite(statement, prediction, language)
        offline.cited_control_code = verify_control_code(
            fallback_control_code, valid_control_codes
        )

        if self.active_provider() == "offline_grounded":
            return offline

        allowed_list = sorted(valid_control_codes)[:40]
        lang_name = "Romanian" if language == "ro" else "English"
        prompt = (
            f"You are a senior Romanian/EU GRC & ISO 27001/NIS2 auditor. Respond ONLY in {lang_name} JSON.\n"
            f"Rewrite the defective corporate policy statement below into an audit-ready, enforceable obligation "
            f"(binding modal verbs, explicit role owner, measurable SLA, retained evidence).\n"
            f"Defects detected: {prediction.defect_labels} | Signals: {prediction.triggered_signals}\n"
            f"Allowed control codes (cite ONLY from this exact list or omit): {allowed_list}\n"
            f"Original statement: {statement.redacted_text or statement.original_text}"
        )
        raw, provider_used = await self._call_llm_json(prompt, _REDLINE_JSON_SCHEMA)
        if not raw or not raw.get("suggested_rewrite"):
            return offline

        effort_raw = str(raw.get("remediation_effort", offline.remediation_effort)).upper()
        effort: RemediationEffort = (
            effort_raw if effort_raw in {"QUICK_WIN", "MODERATE", "STRUCTURAL"} else offline.remediation_effort
        )  # type: ignore[assignment]

        return RedlineSynthesisOutput(
            suggested_rewrite=str(raw["suggested_rewrite"]).strip(),
            suggested_owner=str(raw.get("suggested_owner") or offline.suggested_owner or "").strip() or None,
            remediation_effort=effort,
            cited_control_code=verify_control_code(
                raw.get("cited_control_code"),
                valid_control_codes,
                fallback_code=fallback_control_code,
            ),
            provider_used=provider_used,
        )

    async def synthesize_redlines_batch(
        self,
        items: list[tuple[PolicyStatementItem, PolicyStatementPrediction, str | None]],
        *,
        valid_control_codes: set[str],
        language: Literal["ro", "en"] = "ro",
    ) -> list[RedlineSynthesisOutput]:
        sem = asyncio.Semaphore(max(1, settings.llm_max_concurrency))

        async def _run(
            stmt: PolicyStatementItem,
            pred: PolicyStatementPrediction,
            fb_code: str | None,
        ) -> RedlineSynthesisOutput:
            async with sem:
                return await self.synthesize_redline(
                    statement=stmt,
                    prediction=pred,
                    valid_control_codes=valid_control_codes,
                    language=language,
                    fallback_control_code=fb_code,
                )

        return list(
            await asyncio.gather(*(_run(s, p, fb) for s, p, fb in items))
        )

    async def draft_missing_control(
        self,
        *,
        control: LoadedComplianceControl,
        language: Literal["ro", "en"] = "ro",
        industry: str | None = None,
        numbering_prefix: str | None = None,
        document_title: str | None = None,
    ) -> MissingControlDraftOutput:
        offline = build_grounded_control_clause(
            control,
            language=language,
            industry=industry,
            numbering_prefix=numbering_prefix,
        )
        if self.active_provider() == "offline_grounded":
            return offline

        lang_name = "Romanian" if language == "ro" else "English"
        prompt = (
            f"You are a senior Romanian/EU GRC compliance writer. Respond ONLY in {lang_name} JSON.\n"
            f"Draft a complete, ready-to-insert corporate policy subsection satisfying this control:\n"
            f"- Control Code: {control.control_code} ({control.framework})\n"
            f"- Title: {control.title}\n"
            f"- Statutory Reference: {control.statutory_reference}\n"
            f"- Requirement: {control.requirement_text}\n"
            f"- Mandatory Criteria: {control.mandatory_criteria}\n"
            f"- Document Title: {document_title or 'Corporate Policy'}\n"
            f"- Industry: {industry or 'General Enterprise'}\n"
            f"- Section Numbering Prefix: {numbering_prefix or 'Art. X'}\n"
            "Include binding wording ('trebuie'/'must'), concrete measurable SLAs, named role owner placeholder, "
            "and verifiable audit evidence retention. Never cite repealed laws (no ISO 27001:2013 or Law 362/2018)."
        )
        raw, provider_used = await self._call_llm_json(prompt, _DRAFT_CONTROL_JSON_SCHEMA)
        if not raw or not raw.get("drafted_clause"):
            return offline

        return MissingControlDraftOutput(
            control_code=control.control_code,
            framework=control.framework,
            statutory_reference=control.statutory_reference,
            section_title=str(raw.get("section_title") or offline.section_title).strip(),
            drafted_clause=str(raw["drafted_clause"]).strip(),
            disclaimer=BUSINESS_DISCLAIMER_RO if language == "ro" else BUSINESS_DISCLAIMER_EN,
            provider_used=provider_used,
        )

    def build_executive_summary(
        self,
        *,
        language: Literal["ro", "en"],
        readiness_score: int,
        target_frameworks: list[str],
        assessments: list[ControlAssessmentItem],
        metadata: PolicyMetadata,
        vague_findings_count: int,
        contradictions_count: int = 0,
        sop_audit: SopFlowAuditResult | None = None,
    ) -> str:
        covered = sum(1 for a in assessments if a.status == "COVERED")
        partial = sum(1 for a in assessments if a.status == "PARTIAL")
        missing = sum(1 for a in assessments if a.status == "MISSING")
        conflicting = sum(1 for a in assessments if a.status == "CONFLICTING")
        fw_label = ", ".join(target_frameworks) if target_frameworks else "SOP_QUALITY"

        top_gaps = [
            a.control_code
            for a in assessments
            if a.status in {"CONFLICTING", "MISSING", "PARTIAL"}
        ][:3]
        gaps_text = ", ".join(top_gaps)

        if language == "ro":
            parts = [
                f"Scor Audit Readiness: {readiness_score}/100 (cadre evaluate: {fw_label}).",
                f"Acoperire controale: {covered} acoperite, {partial} parțiale, {missing} lipsă"
                + (f", {conflicting} în conflict legal." if conflicting else "."),
            ]
            if gaps_text:
                parts.append(f"Priorități imediate: {gaps_text}.")
            if vague_findings_count > 0:
                parts.append(
                    f"S-au identificat {vague_findings_count} obligații formulate vag, fără responsabil nominal sau fără SLA."
                )
            if metadata.is_stale or metadata.outdated_references:
                parts.append(
                    "Antetul de guvernanță necesită actualizare (revizuire expirată/lipsă sau referințe legislative abrogate)."
                )
            if sop_audit and sop_audit.issues:
                parts.append(
                    f"Auditul logicii SOP a semnalat {len(sop_audit.issues)} vulnerabilități operaționale (escaladare/excepții/handoffs)."
                )
            if contradictions_count > 0:
                parts.append(
                    f"Motorul NLI a detectat {contradictions_count} contradicții interne sau între politici."
                )
            return " ".join(parts)

        parts = [
            f"Audit Readiness Score: {readiness_score}/100 (frameworks: {fw_label}).",
            f"Control coverage: {covered} covered, {partial} partial, {missing} missing"
            + (f", {conflicting} conflicting." if conflicting else "."),
        ]
        if gaps_text:
            parts.append(f"Top remediation priorities: {gaps_text}.")
        if vague_findings_count > 0:
            parts.append(
                f"Detected {vague_findings_count} unauditable obligations with weak wording, missing owner, or missing SLA."
            )
        if metadata.is_stale or metadata.outdated_references:
            parts.append(
                "Governance header requires attention (missing/stale review cycle or repealed statutory citations)."
            )
        if sop_audit and sop_audit.issues:
            parts.append(
                f"SOP resilience audit flagged {len(sop_audit.issues)} operational workflow gaps."
            )
        if contradictions_count > 0:
            parts.append(
                f"NLI Contradiction Engine detected {contradictions_count} policy conflicts."
            )
        return " ".join(parts)


policy_synthesizer = PolicySynthesizer()
