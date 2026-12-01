"""Unit tests for the Deadline & Auto-Renewal Radar extractor."""

from app.pipeline.deadline_extractor import extract_deadlines


def test_romanian_lease_with_explicit_start_date_auto_renewal_and_deposit() -> None:
    text = (
        "CONTRACT DE ÎNCHIRIERE LOCUINȚĂ încheiat astăzi 01.10.2026.\n"
        "Art. 2. Durata contractului este de 12 luni începând cu 01.10.2026.\n"
        "Contractul se prelungește automat cu încă un an dacă locatarul nu notifică "
        "cu cel puțin 60 de zile înainte de expirare.\n"
        "Art. 3. Chiria se achită până la data de 5 a fiecărei luni.\n"
        "Art. 4. Garanția se restituie în termen de 15 zile de la predarea locuinței."
    )
    radar = extract_deadlines(
        full_text=text,
        contract_type="RENTAL_LEASE",
        language="ro",
    )

    assert radar.detected_start_date == "2026-10-01"
    assert radar.lock_in_months == 12
    assert radar.auto_renews is True
    assert radar.auto_renewal_notice_days == 60
    assert radar.payment_due_day == 5
    assert radar.needs_start_date_input is False

    by_id = {d.id: d for d in radar.deadlines}
    assert "auto-renewal-cutoff" in by_id
    assert by_id["auto-renewal-cutoff"].anchor == "END_DATE"
    assert by_id["auto-renewal-cutoff"].offset_days == -60
    assert by_id["auto-renewal-cutoff"].urgency == "CRITICAL"

    assert "lock-in-end" in by_id
    assert by_id["lock-in-end"].offset_months == 12

    assert "deposit-return-check" in by_id
    assert by_id["deposit-return-check"].offset_days == 15


def test_relative_only_romanian_contract_prompts_for_start_date() -> None:
    text = (
        "Art. 1. Perioada minimă contractuală este de douăsprezece luni.\n"
        "Art. 2. Abonamentul se reînnoiește automat dacă nu este anulat cu treizeci de zile înainte.\n"
        "Art. 3. Conform Legii nr. 193/2000 și OUG nr. 34/2014."
    )
    radar = extract_deadlines(
        full_text=text,
        contract_type="TELECOM",
        language="ro",
    )

    # Statutory years (2000, 2014) must NEVER be misread as contract dates
    assert radar.detected_start_date is None
    assert radar.detected_end_date is None
    assert radar.lock_in_months == 12
    assert radar.auto_renews is True
    assert radar.auto_renewal_notice_days == 30
    assert radar.needs_start_date_input is True

    event_types = {d.event_type for d in radar.deadlines}
    assert "WITHDRAWAL_DEADLINE" in event_types
    assert "AUTO_RENEWAL_CUTOFF" in event_types
    assert "LOCK_IN_END" in event_types


def test_english_subscription_with_explicit_end_date_and_withdrawal() -> None:
    text = (
        "Membership Agreement valid until October 1, 2027.\n"
        "This subscription automatically renews unless you cancel 30 days prior to renewal.\n"
        "Monthly dues are due on the 10th of each month."
    )
    radar = extract_deadlines(
        full_text=text,
        contract_type="GYM_SUBSCRIPTION",
        language="en",
    )

    assert radar.detected_start_date is None
    assert radar.detected_end_date == "2027-10-01"
    assert radar.auto_renews is True
    assert radar.auto_renewal_notice_days == 30
    assert radar.payment_due_day == 10
    # Needs start date because 14-day withdrawal is anchored to START_DATE
    assert radar.needs_start_date_input is True

    by_id = {d.id: d for d in radar.deadlines}
    assert by_id["contract-end"].anchor == "EXACT_DATE"
    assert by_id["contract-end"].exact_date == "2027-10-01"
    assert by_id["auto-renewal-cutoff"].offset_days == -30
    assert by_id["withdrawal-14d"].offset_days == 14


def test_non_auto_renewal_early_exit_notice_window() -> None:
    text = (
        "Contract încheiat la data de 15 ianuarie 2027 pe o durată de 2 ani.\n"
        "Oricare parte poate denunța contractul cu un preaviz scris de 30 de zile."
    )
    radar = extract_deadlines(
        full_text=text,
        contract_type="OTHER",
        language="ro",
    )

    assert radar.detected_start_date == "2027-01-15"
    assert radar.lock_in_months == 24
    assert radar.auto_renews is False
    assert radar.needs_start_date_input is False

    by_id = {d.id: d for d in radar.deadlines}
    assert "early-exit-notice-window" in by_id
    assert by_id["early-exit-notice-window"].offset_days == -30
    assert "auto-renewal-cutoff" not in by_id


def test_neutral_text_without_dates_returns_empty_deadlines() -> None:
    radar = extract_deadlines(
        full_text="Părțile convin să colaboreze cu bună-credință în baza prezentului acord.",
        contract_type="OTHER",
        language="ro",
    )
    assert radar.deadlines == []
    assert radar.needs_start_date_input is False
    assert radar.auto_renews is False
