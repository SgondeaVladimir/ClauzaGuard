from app.pipeline.omission_detector import detect_missing_protections


def test_romanian_lease_detects_all_missing_protections() -> None:
    bare_lease = (
        "CONTRACT DE ÎNCHIRIERE\n\n"
        "1.1. Locatorul închiriază apartamentul situat în București pentru suma de 500 EUR pe lună.\n"
        "1.2. Chiria se achită până la data de 5 a fiecărei luni prin transfer bancar.\n"
        "1.3. Locatarul va plăti o garanție de 500 EUR la semnarea contractului.\n"
    )
    audit = detect_missing_protections(
        full_text=bare_lease,
        contract_type="RENTAL_LEASE",
        language="ro",
        total_clauses=3,
    )

    assert audit.contract_type == "RENTAL_LEASE"
    assert audit.total_checked == 5
    assert audit.missing_count == 5
    assert audit.present_count == 0
    # Short excerpt guardrail must activate for 3-clause / short summaries
    assert audit.is_short_excerpt is True
    assert audit.short_excerpt_note is not None

    missing_codes = {m.code for m in audit.missing_protections}
    assert {
        "HANDOVER_INVENTORY",
        "DEPOSIT_RETURN_DEADLINE",
        "MAJOR_REPAIRS_ALLOCATION",
        "EARLY_EXIT_NOTICE_RULE",
        "LANDLORD_ACCESS_NOTICE",
    } == missing_codes

    # Verify explicit non-alarmist framing on every omission
    for item in audit.missing_protections:
        assert "verifică înainte de semnare" in item.framing_note.lower()
        assert len(item.suggested_clause) > 30


def test_romanian_lease_recognizes_present_protections_with_or_without_diacritics() -> None:
    complete_lease = (
        "CONTRACT DE INCHIRIERE LOCUINTA\n\n"
        "Art. 1. La predarea apartamentului partile semneaza un proces-verbal de predare-primire "
        "cu inventarul mobilierului si indexul contoarelor.\n\n"
        "Art. 2. Garantia va fi restituita integral in termen de 15 zile calendaristice de la predare.\n\n"
        "Art. 3. Reparatiile capitale si structurale (centrala, tevi) sunt in sarcina proprietarului.\n\n"
        "Art. 4. Oricare dintre parti poate denunta unilateral contractul cu un preaviz de 60 de zile.\n\n"
        "Art. 5. Accesul proprietarului in locuinta are loc doar anuntat in prealabil cu acordul chiriasului, "
        "respectand folosinta linistita a bunului.\n\n"
        "Art. 6. Prezentul contract a fost incheiat in doua exemplare originale si cuprinde toate anexele "
        "necesare pentru a depasi cu usurinta pragul minim de lungime pentru un contract complet.\n\n"
        "Art. 7. Facturile de energie electrica, apa, gaze naturale si intretinere se achita lunar de locatar "
        "pe baza documentelor justificative emise de furnizori si de asociatia de proprietari."
    )
    audit = detect_missing_protections(
        full_text=complete_lease,
        contract_type="RENTAL_LEASE",
        language="ro",
        total_clauses=7,
    )

    assert audit.is_short_excerpt is False
    assert audit.short_excerpt_note is None
    assert audit.present_count == 5
    assert audit.missing_count == 0


def test_english_tos_and_subscription_omission_checks() -> None:
    short_tos = "Welcome to our shop. By placing an order you agree to pay the listed price."
    tos_audit = detect_missing_protections(
        full_text=short_tos,
        contract_type="TERMS_OF_SERVICE",
        language="en",
        total_clauses=1,
    )
    assert tos_audit.is_short_excerpt is True
    assert tos_audit.missing_count == 4
    assert all(
        "not found in this file" in m.framing_note.lower()
        for m in tos_audit.missing_protections
    )

    sub_text = (
        "Members may cancel online from their account at any time. "
        "Consumers retain a 14-day right of withdrawal. "
        "After the initial term the plan converts to month-to-month with no automatic renewal. "
        "If fees change, members may cancel without penalty upon 30 days price increase notice."
    )
    sub_audit = detect_missing_protections(
        full_text=sub_text,
        contract_type="GYM_SUBSCRIPTION",
        language="en",
        total_clauses=6,
    )
    assert sub_audit.present_count == 4
    assert sub_audit.missing_count == 0


def test_negotiation_draft_incorporates_missing_protections() -> None:
    from app.pipeline.synthesizer import _offline_generate_action_draft

    audit = detect_missing_protections(
        full_text="Chiria este 500 EUR pe lună.",
        contract_type="RENTAL_LEASE",
        language="ro",
        total_clauses=1,
    )
    draft = _offline_generate_action_draft(
        draft_type="NEGOTIATION_EMAIL",
        language="ro",
        tone="polite",
        findings=[
            {
                "section_heading": "Art. 4 - Garanția",
                "original_text": "Proprietarul reține garanția.",
                "plain_explanation": "Reținere abuzivă a garanției.",
                "suggested_rewrite": "Garanția se restituie în 15 zile.",
                "cited_laws": [
                    {"statute_code": "COD_CIVIL", "article_number": "Art. 1821 alin. (1)"}
                ],
            }
        ],
        missing_protections=[m.model_dump() for m in audit.missing_protections[:2]],
    )
    assert "Proces-verbal de predare-primire" in draft.body_text
    assert "Termen clar de restituire a garanției" in draft.body_text
    assert "nu constituie consultanță juridică oficială" in draft.body_text
