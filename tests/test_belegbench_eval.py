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


def test_a_net_line_is_never_read_as_the_gross_even_when_it_says_betrag_or_summe():
    """Found on development documents: "Nettobetrag 6,33" and "Summe netto 99990,00" were taken as the gross and, with no VAT line, passed as an invoice without VAT."""
    r = read_invoice("Rechnungsnummer: RN-2026-05849\nRechnungsdatum: 24.03.2026\nNettobetrag 6,33 €\nZahlbetrag 7,53 €")
    assert r.gross == 7.53 and r.status == "needs_confirmation"  # net and gross differ and no VAT line explains it
    r = read_invoice("Rechnungsnummer: 2026004372\nDatum: 14.08.2026\nSumme netto 99990,00 €")
    assert r.gross is None and r.status == "needs_confirmation"


def test_base_and_tax_on_one_line_and_the_number_ambiguity_of_a_credit_note():
    r = read_invoice("Rechnungsnummer: A-2026-1234\nRechnungsdatum: 05.05.2026\nEndbetrag 4239,97 €\n19% MwSt. auf 3.563,00 676,97 €")
    assert (r.net, r.vat, r.gross, r.status) == (3563.0, 676.97, 4239.97, "verified")
    credit = read_invoice("Beleg-Nr. 2026009729\nRechnung Nr. 2026-0391 vom 23.06.2026\nDatum 02.07.2026\nNettosumme 100,00\nMwSt 19 % 19,00\nGesamtbetrag 119,00")
    assert credit.number is None and credit.status == "needs_confirmation"  # two different numbers: not guessed


def test_low_word_confidence_of_a_critical_value_blocks_verification():
    from vyvy_core.ocr import OcrPage

    text = "Rechnungsnummer: A-2026-1234\nRechnungsdatum: 05.05.2026\nNettobetrag 100,00\nMwSt 19 % 19,00\nGesamtbetrag 119,00"
    words = [("A-2026-1234", 96.0), ("05.05.2026", 95.0), ("119,00", 95.0)]
    assert read_invoice(text, OcrPage(text, words)).status == "verified"
    assert read_invoice(text, OcrPage(text, [("A-2026-1234", 60.0), ("05.05.2026", 95.0), ("119,00", 95.0)])).status == "needs_confirmation"
    assert read_invoice(text, OcrPage(text, [("05.05.2026", 95.0), ("119,00", 95.0)])).status == "needs_confirmation"  # a token that cannot be tied to the OCR words
    d = OcrPage("x", [("5.", 90.0), ("Mai", 80.0), ("2026", 99.0)])
    assert d.confidence_of("5. Mai 2026") == 80.0


def test_a_reference_date_with_vom_is_not_the_invoice_date_and_two_dates_are_ambiguous():
    """Development documents: "unsere Rechnung 26-0955 vom 15.04.2026" and "Ihre Bestellung vom 21.03.2026" were read as the invoice date."""
    text = "Rechnungsnummer: A-2026-2082\nnach Rücknahme korrigieren wir unsere Rechnung 26-0955 vom 15.04.2026\nGesamtbetrag 119,00"
    assert read_invoice(text).date is None
    two = "Rechnungsdatum: 03.05.2026\nBelegdatum: 04.05.2026\nRechnungsnummer: A-2026-2082"
    assert read_invoice(two).date is None  # two different dates under the labels
    assert read_invoice("Rechnungsdatum: 03.05.2026\nBelegdatum 03.05.2026\nRechnungsnummer: A-2026-2082").date == "2026-05-03"


def test_a_long_token_is_never_cut_at_the_search_window():
    r = read_invoice("Rechnung Nr." + " " * 30 + "INV-2026-5144\nDatum: 12.08.2026\nGesamtbetrag 100,00")
    assert r.number == "INV-2026-5144"


def test_a_number_that_the_ocr_split_by_a_space_is_not_read_as_the_number():
    """Development document: "Rechnung Nr." followed by "INV-2026-51 44" (the OCR broke "INV-2026-5144") was read as INV-2026-51 and passed as verified."""
    r = read_invoice("Rechnung Nr.\nSteinborn GmbH INV-2026-51 44\nDatum: 12.08.2026\nGesamtbetrag 100,00\nGemäß § 19 UStG keine Umsatzsteuer")
    assert r.number is None and r.status == "needs_confirmation"
    assert read_invoice("Rechnungsnummer: INV-2026-5144\nDatum: 12.08.2026").number == "INV-2026-5144"
