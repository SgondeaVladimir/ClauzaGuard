"""Stage 5: Grounded Structured LLM Synthesis, Deterministic Scoring & Action Drafts.

Supports provider-agnostic synthesis:
- Gemini API (primary: Google AI Studio / generativelanguage.googleapis.com, JSON Schema mode)
- OpenAI API (JSON object mode)
- Local Ollama (/api/chat JSON mode)
- Deterministic grounded offline fallback (when no API key is configured yet)

Guarantees:
1. Zero hallucinated law citations: every `cited_laws` item is strictly verified
   against the Stage-4 `RetrievedStatute` context before returning.
2. Deterministic 0-100 Document Risk Score computed mathematically in Python.
3. Mandatory informational legal disclaimer on generated action drafts.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings
from app.pipeline.classifier import ClausePrediction
from app.pipeline.rag_retriever import RetrievedStatute

logger = logging.getLogger("clauzaguard.synthesizer")

DISCLAIMER_RO = (
    "Notă: ClauzaGuard oferă analiză informativă asistată de AI pe baza legislației "
    "publice și nu constituie consultanță juridică oficială."
)
DISCLAIMER_EN = (
    "Note: ClauzaGuard provides AI-assisted informational analysis based on public "
    "legislation and does not constitute official legal advice."
)


class CitedLawOutput(BaseModel):
    statute_code: str
    article_number: str
    snippet: str
    relevance_score: float | None = None


class ClauseSynthesisOutput(BaseModel):
    plain_explanation: str
    consumer_impact: str
    suggested_rewrite: str
    cited_laws: list[CitedLawOutput] = Field(default_factory=list)
    provider_used: str = "offline_grounded"


class ActionDraftOutput(BaseModel):
    subject_line: str
    body_text: str
    provider_used: str = "offline_grounded"


def compute_deterministic_risk_score(
    predictions: list[ClausePrediction],
) -> int:
    """Compute the deterministic 0-100 Risk Score from Section 3 Stage 5.

    RiskScore = min(100, round(sum_{ABUSIVE}(18 * c_i) + sum_{CAUTION}(7 * c_j)))
    """
    raw_score = 0.0
    for pred in predictions:
        if pred.severity == "ABUSIVE":
            raw_score += 18.0 * pred.confidence
        elif pred.severity == "CAUTION":
            raw_score += 7.0 * pred.confidence
    return min(100, round(raw_score))


def _verify_citations(
    llm_cited_ids: list[str],
    retrieved: list[RetrievedStatute],
) -> list[CitedLawOutput]:
    """Strictly filter citations so ONLY articles present in Stage-4 RAG context survive."""
    if not retrieved:
        return []

    by_id: dict[str, RetrievedStatute] = {}
    by_article: dict[str, RetrievedStatute] = {}
    for statute in retrieved:
        composite = f"{statute.statute_code} | {statute.article_number}".lower()
        by_id[composite] = statute
        by_id[statute.id.lower()] = statute
        by_article[statute.article_number.lower()] = statute

    verified: list[CitedLawOutput] = []
    seen_ids: set[str] = set()

    for raw_ref in llm_cited_ids:
        key = raw_ref.strip().lower()
        match = by_id.get(key) or by_article.get(key)
        if match is None:
            # Try substring match strictly within retrieved article numbers + statute codes
            for statute in retrieved:
                if (
                    statute.article_number.lower() in key
                    and statute.statute_code.lower().replace("_", " ") in key.replace("_", " ")
                ):
                    match = statute
                    break
        if match is not None and match.id not in seen_ids:
            seen_ids.add(match.id)
            verified.append(
                CitedLawOutput(
                    statute_code=match.statute_code,
                    article_number=match.article_number,
                    snippet=match.content,
                    relevance_score=match.vector_similarity or match.rrf_score,
                )
            )

    # If LLM returned no valid IDs from the allowed list, attach top retrieved statutes directly
    if not verified:
        for statute in retrieved[:2]:
            verified.append(
                CitedLawOutput(
                    statute_code=statute.statute_code,
                    article_number=statute.article_number,
                    snippet=statute.content,
                    relevance_score=statute.vector_similarity or statute.rrf_score,
                )
            )
    return verified


_FALLBACK_COPY_RO: dict[str, tuple[str, str, str]] = {
    "ILLEGAL_DEPOSIT_RETENTION": (
        "Proprietarul încearcă să îți rețină garanția chiar și pentru uzura normală sau fără justificare obiectivă.",
        "Riști să pierzi integral garanția la predarea locuinței, deși legea te exonerează de răspundere pentru uzura obișnuită.",
        "Garanția va fi restituită integral în termen de 15 zile de la predarea bunului, cu excepția deteriorărilor dovedite care depășesc uzura normală.",
    ),
    "UNILATERAL_MODIFICATION": (
        "Cealaltă parte își rezervă dreptul de a modifica unilateral prețul, condițiile sau de a rezilia contractul fără preaviz și fără acordul tău.",
        "Poți fi supus unor majorări bruște de costuri sau unei rezilieri imediate fără protecția termenului legal de preaviz.",
        "Orice modificare a prețului ori a clauzelor esențiale necesită acordul scris al ambelor părți, iar denunțarea unilaterală respectă termenul legal de preaviz de minimum 60 de zile.",
    ),
    "AUTO_RENEWAL_TRAP": (
        "Contractul se prelungește automat pe o perioadă nouă dacă nu trimiți o notificare cu foarte mult timp înainte.",
        "Poți rămâne blocat într-un nou an contractual cu obligații de plată chiar dacă nu mai dorești serviciul.",
        "La expirarea termenului inițial, contractul continuă pe durată nedeterminată sau se prelungește doar cu acordul expres al consumatorului, cu notificare simplă de 30 de zile.",
    ),
    "DISPROPORTIONATE_PENALTY": (
        "Clauza impune penalități excesive sau plata integrală a întregii perioade rămase în caz de întârziere ori reziliere anticipată.",
        "Te expui unor costuri disproporționat de mari față de prejudiciul real produs furnizorului sau proprietarului.",
        "Penalitățile de întârziere nu pot depăși 0,1% pe zi din suma restantă, iar rezilierea anticipată cu preaviz nu atrage penalități disproporționate.",
    ),
    "LIABILITY_WAIVER": (
        "Furnizorul sau proprietarul încearcă să își excludă complet răspunderea legală pentru defecte, daune sau reparații care îi revin prin lege.",
        "Nu vei putea cere despăgubiri ori remedieri gratuite dacă serviciul sau bunul este defect ori neconform.",
        "Furnizorul răspunde conform legislației aplicabile privind conformitatea bunurilor/serviciilor și își asumă reparațiile capitale și prejudiciile produse din culpa sa.",
    ),
    "RESTRICTED_WITHDRAWAL": (
        "Clauza îți restrânge sau elimină dreptul legal de retragere și rambursare sau impune obstacole birocratice pentru anulare.",
        "Poți pierde banii achitați online, deși legea îți garantează 14 zile de retragere și rambursare în 14 zile.",
        "Consumatorul beneficiază de dreptul legal de retragere în termen de 14 zile calendaristice fără penalități, exercitabil prin email, cu rambursare integrală în maximum 14 zile.",
    ),
    "DATA_EXPLOITATION": (
        "Clauza permite comercializarea, partajarea excesivă sau păstrarea perpetuă a datelor tale personale către terți.",
        "Datele tale personale pot fi vândute sau exploatate comercial fără consimțământ separat și fără posibilitatea ștergerii.",
        "Datele personale sunt prelucrate strict pentru executarea contractului conform GDPR, nu sunt vândute terților, iar consumatorul poate solicita ștergerea oricând.",
    ),
    "UNFAIR_JURISDICTION": (
        "Clauza îți limitează accesul la instanțele din România sau te obligă la arbitraj privat ori instanțe străine costisitoare.",
        "Contestarea unui abuz devine practic imposibilă din cauza costurilor juridice și a distanței.",
        "Eventualele litigii se soluționează pe cale amiabilă sau de către instanțele judecătorești competente de la domiciliul consumatorului, conform legii române.",
    ),
}

_FALLBACK_COPY_EN: dict[str, tuple[str, str, str]] = {
    "ILLEGAL_DEPOSIT_RETENTION": (
        "The landlord reserves the right to withhold your security deposit even for normal wear and tear.",
        "You risk losing your full deposit at move-out despite causing no actual damage beyond ordinary use.",
        "The security deposit shall be refunded in full within 15 days of handover, less documented damages exceeding normal wear and tear.",
    ),
    "UNILATERAL_MODIFICATION": (
        "The provider or landlord claims the right to unilaterally raise prices, alter terms, or terminate without prior notice.",
        "You face sudden cost increases or abrupt termination without the notice period protected by EU/Romanian law.",
        "Material changes to pricing or contract terms require prior written notice of at least 30 days and the consumer's right to cancel without penalty.",
    ),
    "AUTO_RENEWAL_TRAP": (
        "The contract automatically locks you into another full term unless you cancel unusually far in advance.",
        "Missing an early cancellation window can trap you in another year of mandatory payments.",
        "Upon expiration of the initial term, the contract converts to a month-to-month arrangement cancellable at any time with 30 days' written notice.",
    ),
    "DISPROPORTIONATE_PENALTY": (
        "This clause imposes excessive liquidated damages or forces you to pay 100% of remaining fees upon early exit.",
        "You could owe heavily inflated penalties far exceeding any real loss suffered by the provider.",
        "Any termination fee or late-payment penalty shall be strictly proportionate to actual, documented losses and capped by applicable consumer law.",
    ),
    "LIABILITY_WAIVER": (
        "The provider attempts to disclaim all legal warranties and exclude liability for defects or damages.",
        "You could be left with no refund, repair, or compensation if the product or service fails.",
        "Nothing in this agreement excludes or limits statutory consumer warranties (including the mandatory 2-year EU legal guarantee) or liability for fault.",
    ),
    "RESTRICTED_WITHDRAWAL": (
        "This clause blocks your statutory 14-day distance withdrawal right or denies refunds under all circumstances.",
        "You risk forfeiting your payment even when EU/Romanian law entitles you to a penalty-free refund.",
        "Consumers may withdraw from distance contracts within 14 calendar days without penalty via email and receive a full refund within 14 days.",
    ),
    "DATA_EXPLOITATION": (
        "The clause claims broad, perpetual rights to sell or monetize your personal data with third parties.",
        "Your personal information may be shared with marketing brokers without freely given, revocable GDPR consent.",
        "Personal data is processed solely as necessary to deliver the service under EU GDPR, will not be sold to third parties, and may be erased upon request.",
    ),
    "UNFAIR_JURISDICTION": (
        "This clause forces mandatory arbitration or foreign courts and restricts access to local consumer courts.",
        "Enforcing your legal rights becomes prohibitively expensive and impractical.",
        "Disputes shall be resolved amicably or before the competent courts of the consumer's place of residence in accordance with mandatory EU consumer law.",
    ),
}


def _offline_synthesize_clause(
    prediction: ClausePrediction,
    retrieved: list[RetrievedStatute],
    language: Literal["ro", "en"],
) -> ClauseSynthesisOutput:
    primary_trap = prediction.trap_categories[0] if prediction.trap_categories else ""
    copy_map = _FALLBACK_COPY_RO if language == "ro" else _FALLBACK_COPY_EN

    if primary_trap in copy_map:
        plain, impact, rewrite = copy_map[primary_trap]
    elif language == "ro":
        plain = "Această clauză conține formulări dezechilibrate care pot dezavantaja consumatorul."
        impact = "Poate limita drepturile tale contractuale sau genera costuri neprevăzute dacă nu este clarificată înainte de semnare."
        rewrite = "Clauza trebuie reformulată în termeni echilibrați și transparenți, cu respectarea legislației române și europene privind protecția consumatorilor."
    else:
        plain = "This clause contains imbalanced language that may disadvantage the consumer."
        impact = "It may restrict your statutory rights or create unexpected financial exposure unless revised before signing."
        rewrite = "This provision should be revised into balanced, transparent terms compliant with applicable EU and Romanian consumer protection law."

    cited = [
        CitedLawOutput(
            statute_code=s.statute_code,
            article_number=s.article_number,
            snippet=s.content,
            relevance_score=s.vector_similarity or s.rrf_score,
        )
        for s in retrieved[:2]
    ]
    return ClauseSynthesisOutput(
        plain_explanation=plain,
        consumer_impact=impact,
        suggested_rewrite=rewrite,
        cited_laws=cited,
        provider_used="offline_grounded",
    )


def _build_clause_prompt(
    clause_text: str,
    prediction: ClausePrediction,
    retrieved: list[RetrievedStatute],
    language: Literal["ro", "en"],
) -> str:
    lang_label = "Romanian" if language == "ro" else "English"
    statutes_block = "\n".join(
        f"- ID: \"{s.statute_code} | {s.article_number}\"\n"
        f"  Title: {s.statute_title}\n"
        f"  Text: {s.content}"
        for s in retrieved
    )
    return (
        f"You are ClauzaGuard, a strict Romanian & EU consumer contract auditor.\n"
        f"Respond in {lang_label} as strict JSON matching the schema.\n"
        f"CRITICAL RULE: You may ONLY cite article IDs from the RETRIEVED STATUTES list below. "
        f"NEVER invent, modify, or guess any law or article number.\n\n"
        f"REDACTED CONTRACT CLAUSE:\n{clause_text}\n\n"
        f"STAGE-3 CLASSIFIER OUTPUT:\n"
        f"- Severity: {prediction.severity} (confidence: {prediction.confidence})\n"
        f"- Trap Categories: {', '.join(prediction.trap_categories) or 'GENERAL_CAUTION'}\n\n"
        f"RETRIEVED STATUTES (ALLOWED CITATIONS ONLY):\n{statutes_block}\n\n"
        f"Return JSON with:\n"
        f"- plain_language_summary: 1-2 blunt sentences explaining the trap in everyday {lang_label}.\n"
        f"- why_it_matters: concrete financial or legal risk for the consumer.\n"
        f"- cited_articles: array of exact ID strings copied verbatim from the list above.\n"
        f"- suggested_rewrite: fair, balanced replacement wording in {lang_label}."
    )


_CLAUSE_JSON_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "plain_language_summary": {"type": "STRING"},
        "why_it_matters": {"type": "STRING"},
        "cited_articles": {"type": "ARRAY", "items": {"type": "STRING"}},
        "suggested_rewrite": {"type": "STRING"},
    },
    "required": [
        "plain_language_summary",
        "why_it_matters",
        "cited_articles",
        "suggested_rewrite",
    ],
}

_ACTION_JSON_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "subject_line": {"type": "STRING"},
        "body_text": {"type": "STRING"},
    },
    "required": ["subject_line", "body_text"],
}


class GroundedSynthesizer:
    """Provider-agnostic LLM synthesis client with strict citation verification."""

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
                        "contents": [
                            {"role": "user", "parts": [{"text": prompt}]}
                        ],
                        "generationConfig": {
                            "temperature": 0.1,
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
                                logger.warning(
                                    "Gemini model '%s' returned HTTP %d; trying next fallback model.",
                                    model_id,
                                    resp.status_code,
                                )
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
                            "temperature": 0.1,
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
        except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError) as exc:
            logger.warning(
                "LLM provider '%s' failed (%s); falling back to grounded offline synthesizer.",
                provider,
                exc,
            )

        return None, "offline_grounded"

    async def synthesize_clause(
        self,
        *,
        redacted_clause: str,
        prediction: ClausePrediction,
        retrieved: list[RetrievedStatute],
        language: Literal["ro", "en"],
    ) -> ClauseSynthesisOutput:
        prompt = _build_clause_prompt(redacted_clause, prediction, retrieved, language)
        parsed, used_provider = await self._call_llm_json(prompt, _CLAUSE_JSON_SCHEMA)

        if not parsed:
            return _offline_synthesize_clause(prediction, retrieved, language)

        verified_citations = _verify_citations(
            list(parsed.get("cited_articles") or []),
            retrieved,
        )
        return ClauseSynthesisOutput(
            plain_explanation=str(parsed.get("plain_language_summary") or "").strip(),
            consumer_impact=str(parsed.get("why_it_matters") or "").strip(),
            suggested_rewrite=str(parsed.get("suggested_rewrite") or "").strip(),
            cited_laws=verified_citations,
            provider_used=used_provider,
        )

    async def synthesize_clauses_batch(
        self,
        items: list[tuple[str, ClausePrediction, list[RetrievedStatute]]],
        *,
        language: Literal["ro", "en"],
    ) -> list[ClauseSynthesisOutput]:
        if not items:
            return []

        sem = asyncio.Semaphore(max(1, settings.llm_max_concurrency))

        async def _run_one(
            clause_text: str,
            pred: ClausePrediction,
            statutes: list[RetrievedStatute],
        ) -> ClauseSynthesisOutput:
            async with sem:
                return await self.synthesize_clause(
                    redacted_clause=clause_text,
                    prediction=pred,
                    retrieved=statutes,
                    language=language,
                )

        return list(
            await asyncio.gather(
                *(_run_one(text, pred, stats) for text, pred, stats in items)
            )
        )

    def build_executive_summary(
        self,
        *,
        contract_type: str,
        language: Literal["ro", "en"],
        risk_score: int,
        abusive_count: int,
        caution_count: int,
        top_traps: list[str],
    ) -> str:
        trap_str = ", ".join(top_traps[:3]) if top_traps else "clauze generale"
        if language == "ro":
            if abusive_count == 0 and caution_count == 0:
                return (
                    f"Contractul analizat ({contract_type}) are un scor de risc scăzut ({risk_score}/100), "
                    "fără clauze abuzive majore detectate."
                )
            return (
                f"Acest contract ({contract_type}) are un scor de risc de {risk_score}/100, "
                f"cu {abusive_count} clauze abuzive și {caution_count} clauze de atenție "
                f"privind: {trap_str}."
            )

        if abusive_count == 0 and caution_count == 0:
            return (
                f"This {contract_type} agreement scored {risk_score}/100 (Low Risk) "
                "with no high-risk abusive traps detected."
            )
        return (
            f"This {contract_type} agreement scored {risk_score}/100, with "
            f"{abusive_count} abusive clauses and {caution_count} caution items "
            f"involving: {trap_str}."
        )

    async def generate_action_draft(
        self,
        *,
        draft_type: Literal["NEGOTIATION_EMAIL", "ANPC_COMPLAINT", "WITHDRAWAL_NOTICE"],
        language: Literal["ro", "en"],
        tone: Literal["polite", "firm"],
        findings: list[dict[str, Any]],
        missing_protections: list[dict[str, Any]] | None = None,
    ) -> ActionDraftOutput:
        relevant = [f for f in findings if f.get("severity") in {"ABUSIVE", "CAUTION"}] or findings
        missing_list = [
            m for m in (missing_protections or []) if m.get("importance") == "CRITICAL"
        ][:4] or (missing_protections or [])[:3]
        disclaimer = DISCLAIMER_RO if language == "ro" else DISCLAIMER_EN

        # Try live LLM first if configured
        if self.active_provider() != "offline_grounded":
            lang_name = "Romanian" if language == "ro" else "English"
            findings_json = json.dumps(
                [
                    {
                        "section_heading": f.get("section_heading"),
                        "severity": f.get("severity"),
                        "plain_explanation": f.get("plain_explanation"),
                        "suggested_rewrite": f.get("suggested_rewrite"),
                        "cited_laws": f.get("cited_laws", []),
                    }
                    for f in relevant[:8]
                ],
                ensure_ascii=False,
            )
            missing_section = ""
            if draft_type == "NEGOTIATION_EMAIL" and missing_list:
                missing_json = json.dumps(
                    [
                        {
                            "title": m.get("title"),
                            "suggested_clause": m.get("suggested_clause"),
                            "legal_basis": m.get("legal_basis"),
                        }
                        for m in missing_list
                    ],
                    ensure_ascii=False,
                )
                missing_section = (
                    f"\nMISSING PROTECTIONS TO REQUEST ADDING (frame politely as additions to clarify before signing):\n"
                    f"{missing_json}\n"
                )
            prompt = (
                f"Draft a {tone} {draft_type} in {lang_name} for a consumer in Romania/EU.\n"
                f"STRICT RULE: Reference ONLY the findings, missing protections, and statutory articles provided below. "
                f"Do not invent any extra law articles.\n"
                f"Include this disclaimer at the bottom: {disclaimer}\n\n"
                f"FINDINGS:\n{findings_json}\n"
                f"{missing_section}\n"
                f"Return JSON with subject_line and body_text."
            )
            parsed, used_provider = await self._call_llm_json(prompt, _ACTION_JSON_SCHEMA)
            if parsed and parsed.get("subject_line") and parsed.get("body_text"):
                body = str(parsed["body_text"]).strip()
                if disclaimer not in body:
                    body = f"{body}\n\n---\n{disclaimer}"
                return ActionDraftOutput(
                    subject_line=str(parsed["subject_line"]).strip(),
                    body_text=body,
                    provider_used=used_provider,
                )

        # Deterministic legally grounded template fallback
        return _offline_generate_action_draft(
            draft_type=draft_type,
            language=language,
            tone=tone,
            findings=relevant,
            missing_protections=missing_list if draft_type == "NEGOTIATION_EMAIL" else [],
        )


def _format_citations(finding: dict[str, Any]) -> str:
    laws = finding.get("cited_laws") or []
    parts = [
        f"{law.get('statute_code', '')} {law.get('article_number', '')}".strip()
        for law in laws
        if law.get("article_number")
    ]
    return ", ".join(parts) if parts else "Legea nr. 193/2000"


def _offline_generate_action_draft(
    *,
    draft_type: Literal["NEGOTIATION_EMAIL", "ANPC_COMPLAINT", "WITHDRAWAL_NOTICE"],
    language: Literal["ro", "en"],
    tone: Literal["polite", "firm"],
    findings: list[dict[str, Any]],
    missing_protections: list[dict[str, Any]] | None = None,
) -> ActionDraftOutput:
    bullet_lines: list[str] = []
    for idx, f in enumerate(findings[:8], start=1):
        heading = f.get("section_heading") or f"Clauza #{idx}"
        explanation = f.get("plain_explanation") or f.get("original_text", "")[:160]
        rewrite = f.get("suggested_rewrite") or ""
        citations = _format_citations(f)
        if language == "ro":
            line = f"{idx}. {heading} ({citations}): {explanation}"
            if rewrite:
                line += f"\n   Propunere de reformulare: „{rewrite}”"
        else:
            line = f"{idx}. {heading} ({citations}): {explanation}"
            if rewrite:
                line += f'\n   Proposed fair wording: "{rewrite}"'
        bullet_lines.append(line)

    bullets_block = "\n\n".join(bullet_lines)

    missing_block = ""
    if missing_protections:
        m_lines: list[str] = []
        for idx, m in enumerate(missing_protections[:4], start=1):
            title = m.get("title") or m.get("code") or "Protecție lipsă"
            suggested = m.get("suggested_clause") or ""
            if language == "ro":
                m_lines.append(f"- {title}: „{suggested}”" if suggested else f"- {title}")
            else:
                m_lines.append(f'- {title}: "{suggested}"' if suggested else f"- {title}")
        header = (
            "\n\nDe asemenea, pentru claritate deplină înainte de semnare, propun includerea următoarelor aspecte care lipsesc din varianta actuală:\n"
            if language == "ro"
            else "\n\nAdditionally, to ensure clarity before signing, I propose adding the following protections not currently specified in the draft:\n"
        )
        missing_block = header + "\n".join(m_lines)

    bullets_block = f"{bullets_block}{missing_block}"

    if language == "ro":
        if draft_type == "ANPC_COMPLAINT":
            subject = "Sesizare ANPC / SAL-ADR privind posibile clauze abuzive în contract"
            opening = (
                "Către Autoritatea Națională pentru Protecția Consumatorilor (ANPC),\n\n"
                "Subsemnatul [NUME COMPLET], în calitate de consumator, vă rog să analizați "
                "următoarele prevederi potențial abuzive identificate în contractul încheiat cu [DENUMIRE OPERATOR / PROPRIETAR]:"
            )
            closing = (
                "Solicit verificarea conformității acestor clauze cu legislația privind protecția consumatorilor "
                "și dispunerea măsurilor legale pentru eliminarea lor.\n\nCu stimă,\n[NUME COMPLET]\n[DATE DE CONTACT]"
            )
        elif draft_type == "WITHDRAWAL_NOTICE":
            subject = "Notificare exercitare drept legal de retragere (OUG nr. 34/2014)"
            opening = (
                "Bună ziua,\n\n"
                "Prin prezenta vă notific exercitarea dreptului meu legal de retragere din contractul / comanda nr. [NUMĂR], "
                "în termenul legal de 14 zile prevăzut de OUG nr. 34/2014 (Art. 9–13). Menționez următoarele aspecte constatate:"
            )
            closing = (
                "Vă solicit confirmarea scrisă a anulării și rambursarea integrală a sumelor achitate în termen de maximum 14 zile calendaristice.\n\n"
                "Cu stimă,\n[NUME COMPLET]"
            )
        else:
            subject = (
                "Propunere de clarificare și ajustare a câtorva clauze contractuale"
                if tone == "polite"
                else "Solicitare modificare clauze contractuale neconforme înainte de semnare"
            )
            opening = (
                "Bună ziua,\n\n"
                "Am parcurs cu atenție proiectul de contract și doresc să colaborăm în condiții cât mai clare și echilibrate pentru ambele părți. "
                "Înainte de semnare, vă propun ajustarea următoarelor clauze în acord cu legislația aplicabilă:"
                if tone == "polite"
                else "Bună ziua,\n\n"
                "În urma analizei proiectului de contract, am identificat următoarele clauze neconforme cu legislația privind protecția consumatorilor, "
                "pe care solicit să le modificăm înainte de semnare:"
            )
            closing = (
                "Vă mulțumesc pentru deschidere și aștept confirmarea variantei actualizate.\n\nCu stimă,\n[NUME COMPLET]"
                if tone == "polite"
                else "Vă rog să îmi transmiteți forma revizuită a contractului cu aceste modificări operate.\n\nCu stimă,\n[NUME COMPLET]"
            )
        body = f"{opening}\n\n{bullets_block}\n\n{closing}\n\n---\n{DISCLAIMER_RO}"
        return ActionDraftOutput(subject_line=subject, body_text=body, provider_used="offline_grounded")

    # English templates
    if draft_type == "ANPC_COMPLAINT":
        subject = "Formal Consumer Complaint (ANPC / EU ADR) Regarding Unfair Contract Terms"
        opening = (
            "To the Consumer Protection Authority (ANPC / SAL-ADR),\n\n"
            "I hereby submit this formal complaint requesting review of the following potentially unfair contract terms "
            "used by [PROVIDER / LANDLORD NAME]:"
        )
        closing = (
            "I kindly request an official assessment under applicable EU and Romanian consumer protection statutes "
            "and removal of the non-compliant provisions.\n\nSincerely,\n[FULL NAME]\n[CONTACT DETAILS]"
        )
    elif draft_type == "WITHDRAWAL_NOTICE":
        subject = "Notice of 14-Day Statutory Right of Withdrawal (EU Directive 2011/83 / GEO 34/2014)"
        opening = (
            "Hello,\n\n"
            "I hereby notify you that I am exercising my statutory 14-day right of withdrawal from contract/order #[ORDER NUMBER], "
            "noting the following compliance issues:"
        )
        closing = (
            "Please confirm cancellation in writing and refund all payments in full within 14 calendar days.\n\n"
            "Best regards,\n[FULL NAME]"
        )
    else:
        subject = (
            "Proposed Clarifications to Contract Terms Before Signing"
            if tone == "polite"
            else "Required Amendments to Non-Compliant Contract Clauses"
        )
        opening = (
            "Hello,\n\n"
            "Thank you for sharing the agreement. Before signing, I would like to propose balanced revisions "
            "to the following clauses so the agreement aligns with EU and Romanian consumer law:"
            if tone == "polite"
            else "Hello,\n\n"
            "Following review of the draft agreement, the clauses below conflict with mandatory EU/Romanian consumer protections "
            "and must be amended before I can sign:"
        )
        closing = (
            "Thank you for your flexibility — please share the updated draft when ready.\n\nBest regards,\n[FULL NAME]"
            if tone == "polite"
            else "Please send an updated agreement incorporating these revisions.\n\nRegards,\n[FULL NAME]"
        )

    body = f"{opening}\n\n{bullets_block}\n\n{closing}\n\n---\n{DISCLAIMER_EN}"
    return ActionDraftOutput(subject_line=subject, body_text=body, provider_used="offline_grounded")


synthesizer = GroundedSynthesizer()
