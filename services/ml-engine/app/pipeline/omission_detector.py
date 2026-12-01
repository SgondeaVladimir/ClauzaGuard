"""Missing Protections Detector (Omission Audit).

Checks what critical consumer safeguards are suspiciously ABSENT from a contract
based on `contract_type` (e.g. handover inventory, deposit return deadline, major
structural repairs allocation, and early-exit notice rules for Romanian leases).

Framing guardrail:
- Never inflates the deterministic abusive-clause Risk Score.
- Explicitly frames every omission as "Not found in this file — verify before signing"
  (RO: "Lipsă din document — verifică înainte de semnare") and detects short excerpts
  (< 5 clauses or < 900 chars) so partial summaries never look like false alarms.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from app.pipeline.classifier import _fold_diacritics


class LegalBasisRef(BaseModel):
    statute_code: str
    article_number: str


class ProtectionCheckResult(BaseModel):
    code: str
    title: str
    status: Literal["PRESENT", "MISSING"]
    importance: Literal["CRITICAL", "RECOMMENDED"]
    why_it_matters: str
    suggested_clause: str
    legal_basis: LegalBasisRef
    framing_note: str


class OmissionAuditResult(BaseModel):
    contract_type: str
    total_checked: int
    present_count: int
    missing_count: int
    is_short_excerpt: bool
    short_excerpt_note: str | None = None
    missing_protections: list[ProtectionCheckResult] = Field(default_factory=list)
    present_protections: list[ProtectionCheckResult] = Field(default_factory=list)


@dataclass(frozen=True)
class _ProtectionRule:
    code: str
    importance: Literal["CRITICAL", "RECOMMENDED"]
    # All patterns in `required_patterns` must match (logical AND over OR-regexes)
    required_patterns: tuple[re.Pattern[str], ...]
    statute_code: str
    article_number: str
    title_ro: str
    title_en: str
    why_ro: str
    why_en: str
    suggested_ro: str
    suggested_en: str


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_RENTAL_LEASE_RULES: tuple[_ProtectionRule, ...] = (
    _ProtectionRule(
        code="HANDOVER_INVENTORY",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:proces[\-\s]?verbal\s+de\s+predare[\-\s]?primire|"
                r"inventar(?:ul)?\s+(?:bunurilor|mobilierului|apartamentului|locuintei)|"
                r"starea\s+(?:apartamentului|locuintei)\s+la\s+predare|"
                r"handover\s+(?:inventory|protocol|report)|check[\-\s]?in\s+inspection|"
                r"condition\s+report|inventory\s+list)"
            ),
        ),
        statute_code="COD_CIVIL",
        article_number="Art. 1821 alin. (1)",
        title_ro="Proces-verbal de predare-primire și inventar",
        title_en="Handover Inventory (Proces-verbal de predare-primire)",
        why_ro=(
            "Fără un proces-verbal care să consemneze starea inițială, defectele preexistente și "
            "indexul contoarelor, proprietarul îți poate imputa la plecare daune care existau deja."
        ),
        why_en=(
            "Without a signed handover inventory recording pre-existing defects and meter readings, "
            "the landlord can blame you for prior damage when you move out."
        ),
        suggested_ro=(
            "La predarea locuinței părțile semnează un proces-verbal de predare-primire cu inventarul "
            "bunurilor, fotografiile defectelor preexistente și indexul tuturor contoarelor de utilități."
        ),
        suggested_en=(
            "At handover, both parties shall sign a handover protocol documenting the furniture inventory, "
            "pre-existing wear or defects, and initial utility meter readings."
        ),
    ),
    _ProtectionRule(
        code="DEPOSIT_RETURN_DEADLINE",
        importance="CRITICAL",
        required_patterns=(
            _rx(r"(?:garanti[ae]|depozit(?:ul)?|security\s+deposit)"),
            _rx(
                r"(?:restitui[a-z]*|inapoi[a-z]*|return[a-z]*|ramburs[a-z]*|refund[a-z]*)"
                r".{0,70}(?:\d+\s*(?:de\s+)?zile|\d+\s*days|la\s+predare|la\s+incetare|upon\s+(?:handover|move[\-\s]?out|termination))"
                r"|(?:\d+\s*(?:de\s+)?zile|\d+\s*days).{0,55}(?:restitui[a-z]*|inapoi[a-z]*|return[a-z]*|refund[a-z]*)"
            ),
        ),
        statute_code="COD_CIVIL",
        article_number="Art. 1821 alin. (1)",
        title_ro="Termen clar de restituire a garanției",
        title_en="Clear Deposit Return Deadline",
        why_ro=(
            "Dacă nu este trecut un termen concret (ex. 15 zile de la predare), proprietarul poate "
            "amâna pe termen nelimitat returnarea garanției după eliberarea apartamentului."
        ),
        why_en=(
            "Without an explicit return deadline (e.g., 15 days after handover), the landlord can "
            "delay refunding your security deposit indefinitely."
        ),
        suggested_ro=(
            "Garanția va fi restituită integral chiriașului în termen de maximum 15 zile calendaristice "
            "de la predarea locuinței, cu excepția utilităților restante și a daunelor dovedite peste uzura normală."
        ),
        suggested_en=(
            "The security deposit shall be refunded in full within 15 calendar days of property handover, "
            "less unpaid utilities and documented damages exceeding normal wear and tear."
        ),
    ),
    _ProtectionRule(
        code="MAJOR_REPAIRS_ALLOCATION",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:reparati(?:a|i|ile)\s+(?:capitale|structurale|majore|necesare)|"
                r"reparati(?:a|i|ile)\s+(?:in\s+sarcina|efectuate\s+de)\s+(?:locator|proprietar)|"
                r"mentinerea\s+in\s+stare\s+de\s+intrebuintare|"
                r"structural\s+repairs|major\s+repairs|capital\s+repairs|"
                r"landlord\s+(?:is\s+responsible|shall\s+maintain).{0,45}repairs)"
            ),
        ),
        statute_code="COD_CIVIL",
        article_number="Art. 1788 alin. (1)–(3)",
        title_ro="Responsabilitatea pentru reparații capitale/structurale",
        title_en="Major & Structural Repairs Allocation",
        why_ro=(
            "Lipsa unei delimitări clare între reparațiile capitale (centrală, țevi, acoperiș) și "
            "întreținerea curentă duce frecvent la dispute costisitoare când se defectează instalațiile."
        ),
        why_en=(
            "If the lease is silent on who pays for major/structural repairs (boiler, plumbing, electrical), "
            "landlords often try to pass expensive building maintenance onto the tenant."
        ),
        suggested_ro=(
            "Reparațiile capitale, structurale și ale instalațiilor esențiale (centrală, țevi, instalație electrică) "
            "cad exclusiv în sarcina proprietarului conform Art. 1788 Cod Civil; chiriașul suportă doar întreținerea curentă."
        ),
        suggested_en=(
            "Capital, structural, and essential installation repairs (heating, plumbing, electrical) are the sole "
            "responsibility of the landlord; the tenant is only responsible for minor day-to-day upkeep."
        ),
    ),
    _ProtectionRule(
        code="EARLY_EXIT_NOTICE_RULE",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:preaviz(?:ul)?\s+(?:de\s+)?(?:cel\s+putin\s+)?\d+\s*(?:de\s+)?zile|"
                r"denuntare[a]?\s+unilaterala.{0,50}(?:preaviz|\d+\s*(?:de\s+)?zile)|"
                r"reziliere.{0,50}preaviz\s+de\s+\d+|"
                r"\d+[\-\s]?days?\s+(?:prior\s+)?(?:written\s+)?notice|"
                r"early\s+(?:exit|termination)\s+notice|notice\s+period\s+of\s+\d+)"
            ),
        ),
        statute_code="COD_CIVIL",
        article_number="Art. 1824–1825",
        title_ro="Regulă clară de preaviz pentru plecare anticipată",
        title_en="Early-Exit & Termination Notice Rule",
        why_ro=(
            "Fără un termen explicit de preaviz bilateral, poți rămâne blocat în plata chiriei până la "
            "finalul anului sau poți fi notificat să părăsești locuința din scurt."
        ),
        why_en=(
            "Without a clear mutual notice rule, you risk being locked into full-term rent payments "
            "or facing abrupt move-out demands."
        ),
        suggested_ro=(
            "Oricare dintre părți poate denunța unilateral contractul prin notificare scrisă cu un preaviz "
            "de minimum 60 de zile calendaristice (respectând Art. 1824–1825 Cod Civil), fără penalități abuzive."
        ),
        suggested_en=(
            "Either party may terminate this lease by written notice with a minimum 60-day notice period "
            "in accordance with Romanian Civil Code Art. 1824–1825, without disproportionate penalties."
        ),
    ),
    _ProtectionRule(
        code="LANDLORD_ACCESS_NOTICE",
        importance="RECOMMENDED",
        required_patterns=(
            _rx(
                r"(?:acces(?:ul)?\s+(?:proprietarului|locatorului).{0,60}(?:anuntat|acord|prealabil|\d+\s*(?:ore|zile))|"
                r"vizit[ae]\s+(?:anuntat|cu\s+acordul\s+chiriasului)|"
                r"folosint[ae]\s+linistita|"
                r"landlord\s+(?:entry|access).{0,55}(?:notice|consent|24\s*hours)|quiet\s+enjoyment)"
            ),
        ),
        statute_code="COD_CIVIL",
        article_number="Art. 1786–1789",
        title_ro="Notificare prealabilă pentru vizitele proprietarului",
        title_en="Prior Notice Rule for Landlord Entry",
        why_ro=(
            "Specificarea unui acord/anunț prealabil (ex. 24–48 ore) protejează intimitatea și previne "
            "vizitele neanunțate ale proprietarului în apartament."
        ),
        why_en=(
            "Specifying prior notice (e.g., 24–48 hours) protects your privacy and prevents unannounced "
            "landlord visits."
        ),
        suggested_ro=(
            "Proprietarul poate vizita locuința pentru verificări doar cu acordul chiriașului și cu o notificare "
            "prealabilă de cel puțin 48 de ore, cu excepția urgențelor majore (avarii)."
        ),
        suggested_en=(
            "The landlord may inspect the property only with the tenant's consent and at least 48 hours' "
            "advance written notice, except in genuine emergencies."
        ),
    ),
)

_TERMS_OF_SERVICE_RULES: tuple[_ProtectionRule, ...] = (
    _ProtectionRule(
        code="WITHDRAWAL_RIGHT_14D",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:drept(?:ul)?\s+de\s+retragere|retragere\s+in\s+(?:termen\s+de\s+)?14\s+zile|"
                r"retur\s+(?:in\s+)?14\s+zile|14[\-\s]?day[s]?\s+(?:right\s+of\s+)?(?:withdrawal|cooling[\-\s]?off|return))"
            ),
        ),
        statute_code="OUG_34_2014",
        article_number="Art. 9 alin. (1)",
        title_ro="Dreptul legal de retragere de 14 zile",
        title_en="14-Day Statutory Right of Withdrawal",
        why_ro=(
            "Contractele online trebuie să informeze clar consumatorul despre dreptul de retragere "
            "în 14 zile fără penalități; omisiunea prelungește legal termenul cu 12 luni."
        ),
        why_en=(
            "Online/distance contracts must disclose your mandatory 14-day EU/Romanian withdrawal right; "
            "omitting it legally extends your withdrawal window by 12 months."
        ),
        suggested_ro=(
            "Consumatorul are dreptul legal de a se retrage din contract în 14 zile calendaristice "
            "fără a invoca un motiv și fără penalități, conform OUG nr. 34/2014."
        ),
        suggested_en=(
            "Consumers have a mandatory 14-calendar-day right to withdraw from distance contracts "
            "without giving a reason or paying penalties under GEO 34/2014 / EU Directive 2011/83."
        ),
    ),
    _ProtectionRule(
        code="REFUND_DEADLINE_14D",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:ramburs[a-z]*|restitui[a-z]*|refund[a-z]*)"
                r".{0,65}(?:14\s*(?:de\s+)?zile|14\s*days|termen\s+legal)"
            ),
        ),
        statute_code="OUG_34_2014",
        article_number="Art. 13 alin. (1)",
        title_ro="Termen de rambursare de maximum 14 zile",
        title_en="14-Day Refund Obligation",
        why_ro=(
            "Fără un termen clar de rambursare, comercianții pot întârzia returnarea banilor sau pot "
            "încerca să ofere doar vouchere în locul banilor."
        ),
        why_en=(
            "Without an explicit 14-day refund commitment, merchants may delay payouts or push store credit."
        ),
        suggested_ro=(
            "Toate sumele achitate vor fi rambursate prin aceeași metodă de plată în maximum 14 zile "
            "calendaristice de la notificarea retragerii."
        ),
        suggested_en=(
            "All payments shall be refunded to the original payment method within 14 calendar days "
            "of receiving notice of withdrawal."
        ),
    ),
    _ProtectionRule(
        code="LEGAL_CONFORMITY_WARRANTY",
        importance="RECOMMENDED",
        required_patterns=(
            _rx(
                r"(?:garanti[ae]\s+(?:legala\s+)?de\s+conformitate|2\s+ani|24\s+(?:de\s+)?luni|"
                r"2[\-\s]?year\s+(?:legal\s+)?(?:warranty|guarantee)|statutory\s+warranty)"
            ),
        ),
        statute_code="OUG_140_2021",
        article_number="Art. 5 & Art. 9 alin. (1)",
        title_ro="Garanția legală de conformitate de 2 ani",
        title_en="2-Year Legal Conformity Warranty",
        why_ro=(
            "Menționarea garanției legale de 2 ani garantează remedierea, înlocuirea gratuită în 15 zile "
            "sau rambursarea pentru produse neconforme."
        ),
        why_en=(
            "Confirming the mandatory 2-year EU/RO legal conformity guarantee ensures free repair, "
            "replacement, or refund for defective goods."
        ),
        suggested_ro=(
            "Produsele beneficiază de garanția legală de conformitate de 2 ani conform OUG nr. 140/2021, "
            "cu remediere sau înlocuire gratuită în maximum 15 zile calendaristice."
        ),
        suggested_en=(
            "Goods carry the mandatory 2-year EU/Romanian legal conformity guarantee under GEO 140/2021, "
            "with free repair, replacement, or refund."
        ),
    ),
    _ProtectionRule(
        code="GDPR_DATA_ERASURE",
        importance="RECOMMENDED",
        required_patterns=(
            _rx(
                r"(?:dreptul\s+de\s+stergere|dreptul\s+de\s+a\s+fi\s+uitat|gdpr|regulamentul\s*\(ue\)\s*2016/679|"
                r"right\s+to\s+erasure|delete\s+your\s+(?:personal\s+)?data|data\s+deletion)"
            ),
        ),
        statute_code="EU_GDPR",
        article_number="Art. 17 alin. (1)",
        title_ro="Drepturile GDPR și ștergerea datelor personale",
        title_en="GDPR Data Rights & Right to Erasure",
        why_ro=(
            "Lipsa mențiunilor despre ștergerea datelor și retragerea consimțământului îngreunează "
            "eliminarea datelor tale personale după închiderea contului."
        ),
        why_en=(
            "Omitting GDPR erasure and consent-withdrawal disclosures makes it harder to get your "
            "personal data deleted when you close an account."
        ),
        suggested_ro=(
            "Utilizatorul își poate exercita oricând drepturile GDPR (acces, rectificare, retragere "
            "consimțământ și ștergerea datelor) printr-o solicitare simplă pe email."
        ),
        suggested_en=(
            "Users may exercise their EU GDPR rights—including consent withdrawal and full data erasure—"
            "at any time via a simple email request."
        ),
    ),
)

_SUBSCRIPTION_RULES: tuple[_ProtectionRule, ...] = (
    _ProtectionRule(
        code="SIMPLE_ONLINE_CANCELLATION",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:anulare[a]?\s+(?:online|prin\s+email|din\s+cont)|reziliere\s+(?:online|prin\s+email)|"
                r"cancel\s+(?:online|anytime|via\s+email|from\s+your\s+account))"
            ),
        ),
        statute_code="LEGEA_363_2007",
        article_number="Art. 8–9",
        title_ro="Metodă simplă de anulare (email / cont online)",
        title_en="Simple Cancellation Method (Online / Email)",
        why_ro=(
            "Dacă nu se menționează anularea prin email sau din cont, furnizorul poate impune "
            "obstacole birocratice (prezență fizică sau scrisoare recomandată)."
        ),
        why_en=(
            "Without an explicit online/email cancellation channel, gyms and telecom providers often "
            "require in-person visits or registered mail to block cancellations."
        ),
        suggested_ro=(
            "Abonamentul poate fi anulat oricând prin aceeași modalitate simplă în care a fost activat "
            "(din contul online sau prin email), fără obligația prezenței fizice."
        ),
        suggested_en=(
            "The subscription may be cancelled at any time via email or online account settings, "
            "with no in-person visit or registered-mail requirement."
        ),
    ),
    _ProtectionRule(
        code="PRICE_INCREASE_EXIT_RIGHT",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:notificare\s+(?:prealabila\s+)?de\s+\d+\s+zile.{0,65}(?:tarif|pret|rezili[a-z]*\s+fara\s+penalitati)|"
                r"dreptul\s+de\s+a\s+rezilia\s+fara\s+penalitati|"
                r"cancel\s+without\s+penalty.{0,50}(?:price|fee)\s+(?:change|increase))"
            ),
        ),
        statute_code="LEGEA_193_2000",
        article_number="Anexa lit. j)",
        title_ro="Drept de reziliere gratuită la majorarea tarifului",
        title_en="Penalty-Free Exit on Price Increases",
        why_ro=(
            "Fără dreptul explicit de reziliere fără penalități la modificarea prețului, poți fi obligat "
            "să plătești tarife majorate pe toată durata contractuală rămasă."
        ),
        why_en=(
            "Without an explicit penalty-free exit clause upon price hikes, providers may raise monthly "
            "fees while still enforcing early-termination penalties."
        ),
        suggested_ro=(
            "Orice majorare a tarifului va fi notificată cu cel puțin 30 de zile înainte, timp în care "
            "consumatorul are dreptul să rezilieze contractul fără penalități."
        ),
        suggested_en=(
            "Any price increase requires at least 30 days' advance written notice, during which the "
            "consumer may cancel the agreement without penalty."
        ),
    ),
    _ProtectionRule(
        code="RENEWAL_NOTICE_REMINDER",
        importance="RECOMMENDED",
        required_patterns=(
            _rx(
                r"(?:notificare\s+(?:inainte\s+de\s+)?(?:reinnoire|prelungire)|"
                r"fara\s+prelungire\s+automata|durata\s+nedeterminata\s+dupa\s+perioada\s+initiala|"
                r"renewal\s+reminder|month[\-\s]?to[\-\s]?month|no\s+automatic\s+renewal)"
            ),
        ),
        statute_code="LEGEA_193_2000",
        article_number="Anexa lit. h)",
        title_ro="Regulă transparentă privind reînnoirea la expirare",
        title_en="Transparent Renewal / Reminder Rule",
        why_ro=(
            "Lipsa unei reguli clare pentru finalul perioadei minime duce frecvent la prelungiri automate "
            "neașteptate cu încă 12 luni."
        ),
        why_en=(
            "Silence on what happens when the initial term ends often hides silent 12-month lock-ins."
        ),
        suggested_ro=(
            "După expirarea perioadei inițiale, abonamentul continuă pe durată nedeterminată (lunar), "
            "cu posibilitate de anulare oricând cu 30 de zile preaviz."
        ),
        suggested_en=(
            "After the initial term, the subscription converts to a month-to-month plan cancellable "
            "at any time with 30 days' notice."
        ),
    ),
    _TERMS_OF_SERVICE_RULES[0],  # 14-day withdrawal right
)

_EMPLOYMENT_RULES: tuple[_ProtectionRule, ...] = (
    _ProtectionRule(
        code="PROBATION_AND_NOTICE_PERIOD",
        importance="CRITICAL",
        required_patterns=(
            _rx(r"(?:perioad[ae]\s+de\s+proba|preaviz|probation\s+period|notice\s+period)")
        ,),
        statute_code="CODUL_MUNCII",
        article_number="Art. 31 & Art. 81",
        title_ro="Perioada de probă și termenul de preaviz",
        title_en="Probation & Resignation Notice Period",
        why_ro=(
            "Contractul trebuie să precizeze exact durata perioadei de probă și termenul de preaviz "
            "(max. 20 zile lucrătoare funcții execuție / 45 zile conducere)."
        ),
        why_en=(
            "Employment agreements must clearly state the probation duration and statutory resignation "
            "notice period (capped at 20/45 working days under Romanian Labor Code)."
        ),
        suggested_ro=(
            "Termenul de preaviz respectă limitele legale din Codul Muncii (maximum 20 de zile lucrătoare "
            "pentru funcții de execuție și 45 de zile lucrătoare pentru funcții de conducere)."
        ),
        suggested_en=(
            "Probation and resignation notice periods strictly follow Romanian Labor Code statutory caps."
        ),
    ),
    _ProtectionRule(
        code="OVERTIME_COMPENSATION",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:ore(?:le)?\s+suplimentare|munca\s+suplimentara|spor\s+(?:de\s+)?(?:75%|ore\s+suplimentare)|"
                r"ore\s+libere\s+platite|overtime\s+(?:pay|compensation|time\s+off))"
            ),
        ),
        statute_code="CODUL_MUNCII",
        article_number="Art. 122–123",
        title_ro="Compensarea orelor suplimentare",
        title_en="Overtime Compensation Rule",
        why_ro=(
            "Lipsa unei clauze privind compensarea muncii suplimentare (ore libere plătite sau spor minim 75%) "
            "lasă deschisă ușa muncii neplătite peste program."
        ),
        why_en=(
            "Without explicit overtime rules (paid time off or minimum 75% pay premium), employees often "
            "face uncompensated overtime expectations."
        ),
        suggested_ro=(
            "Munca suplimentară se efectuează doar cu acordul salariatului și se compensează prin ore libere "
            "plătite în 90 de zile sau printr-un spor de minimum 75% din salariul de bază."
        ),
        suggested_en=(
            "Overtime requires employee consent and is compensated with paid time off within 90 days "
            "or a minimum 75% wage supplement."
        ),
    ),
    _ProtectionRule(
        code="PAID_ANNUAL_LEAVE",
        importance="RECOMMENDED",
        required_patterns=(
            _rx(r"(?:concediu(?:l)?\s+de\s+odihna|annual\s+leave|paid\s+vacation|minimum\s+20\s+(?:working\s+)?days)")
        ,),
        statute_code="CODUL_MUNCII",
        article_number="Art. 145",
        title_ro="Concediul de odihnă anual plătit (min. 20 zile)",
        title_en="Paid Annual Leave Entitlement (min. 20 days)",
        why_ro=(
            "Numărul exact de zile de concediu de odihnă plătit (minim legal 20 zile lucrătoare/an) "
            "trebuie menționat expres în contractul individual de muncă."
        ),
        why_en=(
            "Your exact paid annual leave allowance (statutory minimum 20 working days/year in Romania) "
            "must be stated clearly in the employment agreement."
        ),
        suggested_ro=(
            "Salariatul beneficiază anual de un concediu de odihnă plătit de cel puțin 21 de zile lucrătoare, "
            "conform Codului Muncii."
        ),
        suggested_en=(
            "The employee is entitled to at least 21 paid working days of annual leave per calendar year."
        ),
    ),
    _ProtectionRule(
        code="IP_AND_NONCOMPETE_COMPENSATION",
        importance="RECOMMENDED",
        required_patterns=(
            _rx(
                r"(?:indemnizati[ae]\s+de\s+neconcurenta|clauz[ae]\s+de\s+neconcurenta|"
                r"proprietate\s+intelectuala|non[\-\s]?compete\s+compensation|intellectual\s+property)"
            ),
        ),
        statute_code="CODUL_MUNCII",
        article_number="Art. 21",
        title_ro="Delimitarea IP / indemnizație pentru neconcurență",
        title_en="IP Boundaries & Paid Non-Compete Disclosure",
        why_ro=(
            "În România, o clauză de neconcurență este nulă fără indemnizație lunară de cel puțin 50% din "
            "media veniturilor, iar drepturile IP personale (side-projects) trebuie delimitate clar."
        ),
        why_en=(
            "Under Romanian law, any post-employment non-compete requires a mandatory monthly allowance "
            "of at least 50% of average pay, and personal projects outside work hours should remain yours."
        ),
        suggested_ro=(
            "Drepturile de proprietate intelectuală revin angajatorului strict pentru lucrările create în "
            "îndeplinirea atribuțiilor de serviciu; orice clauză de neconcurență necesită indemnizație legală."
        ),
        suggested_en=(
            "IP assignment covers strictly work created within job duties; any post-employment non-compete "
            "requires statutory monthly compensation under Labor Code Art. 21."
        ),
    ),
)

_GENERIC_RULES: tuple[_ProtectionRule, ...] = (
    _ProtectionRule(
        code="CLEAR_TERMINATION_TERMS",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:preaviz|denuntare\s+unilaterala|incetare[a]?\s+contractului|"
                r"termination\s+(?:notice|clause)|cancel\s+this\s+agreement)"
            ),
        ),
        statute_code="LEGEA_193_2000",
        article_number="Anexa lit. g)",
        title_ro="Condiții clare și echilibrate de încetare / preaviz",
        title_en="Balanced Termination & Notice Terms",
        why_ro=(
            "Fără condiții clare de ieșire din contract pentru ambele părți, încheierea colaborării "
            "poate deveni dificilă sau costisitoare."
        ),
        why_en=(
            "Without clear mutual exit and notice terms, ending the contract later can lead to disputes or fees."
        ),
        suggested_ro=(
            "Oricare dintre părți poate înceta prezentul contract printr-o notificare scrisă transmisă cu "
            "cel puțin 30 de zile înainte, fără penalități disproporționate."
        ),
        suggested_en=(
            "Either party may terminate this agreement with at least 30 days' written notice without "
            "disproportionate penalties."
        ),
    ),
    _ProtectionRule(
        code="TOTAL_PRICE_TRANSPARENCY",
        importance="CRITICAL",
        required_patterns=(
            _rx(
                r"(?:pret(?:ul)?\s+total|cu\s+tva|fara\s+costuri\s+ascunse|tarif(?:ul)?\s+lunar|"
                r"chiria\s+lunara|total\s+price|all\s+taxes\s+included|monthly\s+fee)"
            ),
        ),
        statute_code="OUG_34_2014",
        article_number="Art. 6 alin. (1)",
        title_ro="Preț total și absența taxelor ascunse",
        title_en="Total Price & Hidden-Fee Transparency",
        why_ro=(
            "Contractul trebuie să indice clar suma finală de plată (cu TVA/taxe incluse) pentru a evita "
            "comisioane suplimentare neanunțate."
        ),
        why_en=(
            "The contract should state the final all-in price (taxes and recurring fees included) to avoid "
            "surprise surcharges."
        ),
        suggested_ro=(
            "Prețul total convenit include toate taxele și comisioanele aplicabile; nicio taxă suplimentară "
            "nu poate fi percepută fără acordul scris prealabil al consumatorului."
        ),
        suggested_en=(
            "The stated total price includes all applicable taxes and mandatory fees; no additional charges "
            "apply without prior written consumer consent."
        ),
    ),
    _ProtectionRule(
        code="DISPUTE_RESOLUTION_LOCAL_COURT",
        importance="RECOMMENDED",
        required_patterns=(
            _rx(
                r"(?:instantele\s+(?:judecatoresti\s+)?competente\s+din\s+romania|"
                r"domiciliul\s+consumatorului|anpc|sal[\-\s]?adr|"
                r"competent\s+courts|consumer\s+dispute\s+resolution|governing\s+law)"
            ),
        ),
        statute_code="LEGEA_193_2000",
        article_number="Anexa lit. t)",
        title_ro="Legea aplicabilă și accesul la instanțele locale / ANPC",
        title_en="Governing Law & Local Consumer Court Access",
        why_ro=(
            "Clarificarea instanțelor competente din România și a soluționării alternative (SAL-ADR / ANPC) "
            "îți protejează dreptul accesibil de a contesta eventuale abuzuri."
        ),
        why_en=(
            "Confirming local governing law and consumer court / ADR access ensures you can enforce your "
            "rights affordably if a dispute arises."
        ),
        suggested_ro=(
            "Eventualele litigii se soluționează pe cale amiabilă, prin proceduri SAL-ADR/ANPC sau de către "
            "instanțele judecătorești competente de la domiciliul consumatorului."
        ),
        suggested_en=(
            "Disputes shall be resolved amicably, through EU/Romanian ADR mechanisms, or before the competent "
            "courts of the consumer's place of residence."
        ),
    ),
)

_RULES_BY_TYPE: dict[str, tuple[_ProtectionRule, ...]] = {
    "RENTAL_LEASE": _RENTAL_LEASE_RULES,
    "TERMS_OF_SERVICE": _TERMS_OF_SERVICE_RULES,
    "GYM_SUBSCRIPTION": _SUBSCRIPTION_RULES,
    "TELECOM": _SUBSCRIPTION_RULES,
    "EMPLOYMENT": _EMPLOYMENT_RULES,
    "INSURANCE": _GENERIC_RULES,
    "OTHER": _GENERIC_RULES,
}


def detect_missing_protections(
    *,
    full_text: str,
    contract_type: str,
    language: Literal["ro", "en"],
    total_clauses: int,
) -> OmissionAuditResult:
    """Audit a contract for missing critical consumer protections based on contract_type."""
    normalized_type = (contract_type or "OTHER").upper().strip()
    rules = _RULES_BY_TYPE.get(normalized_type, _GENERIC_RULES)
    folded_text = _fold_diacritics(full_text)

    is_short_excerpt = total_clauses < 5 or len(full_text.strip()) < 900
    short_excerpt_note: str | None = None
    if is_short_excerpt:
        short_excerpt_note = (
            "Fragment scurt detectat — elementele de mai jos nu au fost găsite în acest text. "
            "Verifică dacă ele apar în contractul complet înainte de semnare."
            if language == "ro"
            else "Short excerpt detected — items below were not found in this snippet. "
            "Verify whether they appear in the full contract before signing."
        )

    framing_missing = (
        "Lipsă din acest document — verifică înainte de semnare."
        if language == "ro"
        else "Not found in this file — verify before signing."
    )
    framing_present = (
        "Clauză de protecție identificată în document."
        if language == "ro"
        else "Protection found in this file."
    )

    missing: list[ProtectionCheckResult] = []
    present: list[ProtectionCheckResult] = []

    for rule in rules:
        is_found = all(bool(p.search(folded_text)) for p in rule.required_patterns)
        item = ProtectionCheckResult(
            code=rule.code,
            title=rule.title_ro if language == "ro" else rule.title_en,
            status="PRESENT" if is_found else "MISSING",
            importance=rule.importance,
            why_it_matters=rule.why_ro if language == "ro" else rule.why_en,
            suggested_clause=rule.suggested_ro if language == "ro" else rule.suggested_en,
            legal_basis=LegalBasisRef(
                statute_code=rule.statute_code,
                article_number=rule.article_number,
            ),
            framing_note=framing_present if is_found else framing_missing,
        )
        if is_found:
            present.append(item)
        else:
            missing.append(item)

    return OmissionAuditResult(
        contract_type=normalized_type,
        total_checked=len(rules),
        present_count=len(present),
        missing_count=len(missing),
        is_short_excerpt=is_short_excerpt,
        short_excerpt_note=short_excerpt_note,
        missing_protections=missing,
        present_protections=present,
    )
