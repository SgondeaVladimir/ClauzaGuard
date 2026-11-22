import logging

from app.pipeline.pii_scrubber import (
    PIIScrubber,
    validate_romanian_cnp,
    validate_romanian_iban,
)


def _make_valid_cnp(first_12: str) -> str:
    """Compute the official Romanian modulo-11 control digit for a 12-digit prefix."""
    key = (2, 7, 9, 1, 4, 6, 3, 5, 8, 2, 7, 9)
    total = sum(int(first_12[i]) * key[i] for i in range(12))
    rem = total % 11
    ctrl = 1 if rem == 10 else rem
    return f"{first_12}{ctrl}"


def test_validate_romanian_cnp_valid_and_invalid() -> None:
    valid_1990 = _make_valid_cnp("190051540001")
    valid_2004_leap = _make_valid_cnp("504022912345")
    valid_county_70 = _make_valid_cnp("285110370012")

    assert validate_romanian_cnp(valid_1990) is True
    assert validate_romanian_cnp(valid_2004_leap) is True
    assert validate_romanian_cnp(valid_county_70) is True

    # Tampered control digit must fail modulo-11 check
    bad_ctrl_digit = str((int(valid_1990[-1]) + 1) % 10)
    assert validate_romanian_cnp(valid_1990[:-1] + bad_ctrl_digit) is False

    # Non-leap-year Feb 29 (1991 is not a leap year) must fail
    assert validate_romanian_cnp(_make_valid_cnp("191022940001")) is False

    # Invalid month (13) or county (99) must fail
    assert validate_romanian_cnp(_make_valid_cnp("190131540001")) is False
    assert validate_romanian_cnp(_make_valid_cnp("190051599001")) is False
    assert validate_romanian_cnp("12345") is False


def test_validate_romanian_iban() -> None:
    assert validate_romanian_iban("RO49AAAA1B31007593840000") is True
    assert validate_romanian_iban("RO49 AAAA 1B31 0075 9384 0000") is True
    assert validate_romanian_iban("RO00AAAA1B31007593840000") is False
    assert validate_romanian_iban("DE89370400440532013000") is False


def test_scrubber_masks_all_romanian_pii_without_leaking_in_logs(caplog) -> None:
    cnp = _make_valid_cnp("190051540001")
    iban_compact = "RO49AAAA1B31007593840000"
    iban_spaced = "RO49 AAAA 1B31 0075 9384 0000"
    phone_mobile = "+40 721 234 567"
    phone_local = "0744.555.666"
    email = "andrei.popescu@exemplu.ro"
    ci_series_num = "RX 123456"

    contract_text = (
        f"Subsemnatul Andrei Popescu, identificat prin C.I. seria {ci_series_num}, "
        f"CNP {cnp}, telefon {phone_mobile} sau {phone_local}, email {email}, "
        f"achită chiria în contul IBAN {iban_compact} (alternativ {iban_spaced}), "
        "conform Legii nr. 193/2000 și Art. 1821 din Codul Civil."
    )

    scrubber = PIIScrubber()
    with caplog.at_level(logging.INFO, logger="clauzaguard.pii_scrubber"):
        result = scrubber.scrub_text(contract_text)

    # Every sensitive value must be completely absent from redacted text
    for secret in (cnp, iban_compact, iban_spaced, phone_mobile, phone_local, email, ci_series_num):
        assert secret not in result.redacted_text
        assert secret not in repr(result)
        assert secret not in caplog.text

    # Placeholders must appear cleanly
    assert "[CNP_REDACTED]" in result.redacted_text
    assert result.redacted_text.count("[IBAN_REDACTED]") == 2
    assert result.redacted_text.count("[PHONE_REDACTED]") == 2
    assert "[EMAIL_REDACTED]" in result.redacted_text
    assert "[ID_REDACTED]" in result.redacted_text

    # Legal citations and Romanian diacritics must be preserved untouched
    assert "Legii nr. 193/2000" in result.redacted_text
    assert "Art. 1821" in result.redacted_text
    assert "achită" in result.redacted_text
    assert "și" in result.redacted_text

    # Counts & in-memory restoration check
    assert result.counts_by_type == {
        "IBAN": 2,
        "EMAIL": 1,
        "CNP": 1,
        "PHONE": 2,
        "ID": 1,
    }
    assert result.redacted_count == 7
    assert result.restore(result.redacted_text) == contract_text


def test_scrubber_ignores_invalid_13_digit_numbers() -> None:
    fake_13 = "1900515400019"  # Almost certainly wrong control digit unless coincidentally matching
    if validate_romanian_cnp(fake_13):
        fake_13 = "1900515400018"
    text = f"Număr de înregistrare internă: {fake_13} pentru dosarul 2026."
    result = PIIScrubber().scrub_text(text)
    assert result.redacted_count == 0
    assert fake_13 in result.redacted_text
