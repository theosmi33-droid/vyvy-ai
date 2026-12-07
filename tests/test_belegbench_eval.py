import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import belegbench_eval as bb  # noqa: E402
from vyvy_core.invoice_fields import read_invoice, to_float  # noqa: E402

TEXT = """Musterfirma GmbH
Rechnung
Rechnungsnummer: RE-2026-0815
Rechnungsdatum: 18.03.2026
Pos 1 Beratung 2 Std. 85,00 170,00
Nettobetrag 170,00 EUR
Umsatzsteuer 19 % 32,30 EUR
Gesamtbetrag 202,30 EUR
"""
GT = {"invoice_number": "RE-2026-0815", "invoice_date": "2026-03-18", "total": 202.3}


def test_rules_read_number_date_and_a_gross_that_net_plus_vat_explains():
    r = read_invoice(TEXT)
    assert (r.number, r.date, r.net, r.vat, r.gross, r.status) == ("RE-2026-0815", "2026-03-18", 170.0, 32.3, 202.3, "verified")


def test_a_misread_digit_makes_the_gross_unexplained_so_it_is_not_verified():
    r = read_invoice(TEXT.replace("202,30", "202,80"))
    assert r.gross == 202.8 and r.status == "needs_confirmation" and "nicht durch Netto" in " ".join(r.notes)


def test_textual_months_austrian_spelling_and_swiss_amounts():
    assert read_invoice("Rechnungsdatum: 5. Jänner 2026 Rechnungsnummer: R-2026-77").date == "2026-01-05"
    assert to_float("1'234,50") == 1234.5 and to_float("1.234,50") == 1234.5 and to_float("1,234.50") == 1234.5 and to_float("12") is None


def test_missing_number_or_date_is_never_verified():
    r = read_invoice("Nettobetrag 100,00\nUmsatzsteuer 19 % 19,00\nGesamtbetrag 119,00")
    assert r.status == "needs_confirmation" and r.gross == 119.0


def test_small_business_invoice_without_vat_is_verified_only_with_the_statutory_note():
    note = "Rechnungsnummer: R-2026-1001\nRechnungsdatum: 01.02.2026\nGesamtbetrag 119,00 EUR\nGemäß § 19 UStG wird keine Umsatzsteuer berechnet (Kleinunternehmer)."
    assert read_invoice(note).status == "verified"
    assert read_invoice(note.split("Gemäß")[0]).status == "needs_confirmation"


def test_evaluation_counts_verified_but_wrong_as_the_critical_case_and_splits_dev_from_held_out():
    ok = {"image": b"1", "ground_truth": json.dumps(GT), "degraded": False}
    wrong_total = {"image": b"2", "ground_truth": json.dumps({**GT, "total": 999.0}), "degraded": True}  # the document says 202,30, the truth says 999: a verified wrong reading
    unreadable = {"image": b"3", "ground_truth": json.dumps(GT), "degraded": True}
    texts = {b"1": TEXT, b"2": TEXT, b"3": "kaum lesbar"}
    res = bb.evaluate([ok, wrong_total, unreadable], lambda img: texts[img], dev=1)
    assert res["dev"]["documents"] == 1 and res["held_out"]["documents"] == 2
    assert res["held_out"]["verified_but_wrong"] == 1 and res["held_out"]["degraded"]["needs_confirmation"] == 0.5
    assert res["held_out"]["per_field"]["total"] == {"correct": 0, "not_found": 1, "wrong": 1}
