import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ocr_bench as ob  # noqa: E402

TEXT = """Rechnung
Rechnungsnummer: RE-2026-6305
Rechnungsdatum: 05.07.2026
Nettobetrag: 5.886,34 EUR
Umsatzsteuer 19 %: 1.118,40 EUR
Gesamtbetrag brutto: 7.004,74 EUR
IBAN DE02 1203 0000 0000 2020 51"""


def test_parse_invoice_reads_the_fields_by_rule():
    f = ob.parse_invoice(TEXT)
    assert (f["rechnungsnummer"], f["datum"], f["brutto"], f["netto"], f["ust"]) == ("RE-2026-6305", "05.07.2026", "7.004,74", "5.886,34", "1.118,40")
    assert ob.arithmetic_ok(f) is True


def test_a_misread_digit_is_a_strict_failure_and_the_arithmetic_check_catches_it():
    f = ob.parse_invoice(TEXT.replace("7.004,74", "7.004,71"))
    assert f["brutto"] == "7.004,71" and ob.arithmetic_ok(f) is False


def test_missing_fields_stay_none_and_the_check_is_undecided():
    f = ob.parse_invoice("Rechnung ohne Angaben")
    assert f["brutto"] is None and ob.arithmetic_ok(f) is None


def test_a_dropped_thousands_dot_is_not_accepted_as_exact():
    f = ob.parse_invoice(TEXT.replace("7.004,74", "7004,74"))
    assert f["brutto"] == "7004,74"  # parsed as written; the strict comparison with "7.004,74" then fails and is reported
