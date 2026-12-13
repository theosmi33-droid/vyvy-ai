"""Amount questions about an invoice: the field is read from the document and checked by arithmetic (net + VAT = gross), also with typing errors in the labels."""

import datetime as dt

from vyvy_core import invoice_answer as A
from vyvy_core import tools as T
from vyvy_core.acceptance import ANNA
from vyvy_core.data import FixtureData
from vyvy_core.invoice_fields import read_invoice

LIST_LAYOUT = (
    "Pfeiffer Bau GmbH & Co. KG\nRechnung RE-2026-0001\nRechnungsdatum: 26.09.2026\n1. Außenanlagen  60 x 78,00 € = 4.680,00 €\n"
    "Nettobetrag: 4.930,00 €\nUmsatzsteuer 19 %: 936,70 €\nGesamtbetrag: 5.866,70 €\nZahlbar bis 10.10.2026\n"
)
EQUATION_LAYOUT = "Kaiser Systemhaus AG\nRECHNUNG Nr. RE-2026-0003 vom 01.10.2026\nPos. Rohbau: 3.120,00 € netto\nSumme netto 3.240,00 € + MwSt 615,60 € = Brutto 3.855,60 €\nFällig: 15.10.2026\n"


def _fx(*texts):
    fx = FixtureData()
    for i, t in enumerate(texts):
        fx.docs[f"d{i}"] = {"tenant": "t1", "pages": [t]}
    return fx


def _ask(fx, doc, query):
    return T.pdf_find(ANNA, fx, dt.date(2026, 12, 1), doc_id=doc, query=query)


def test_field_of_maps_phrases_to_invoice_fields_not_to_compound_words():
    assert A.field_of("kostet insgesamt") == "gross" and A.field_of("Gesamtbetrag") == "gross" and A.field_of("Rechnungsbetrg") == "gross"
    assert A.field_of("Nettobetrag") == "net" and A.field_of("ohne Steuer") == "net"
    assert A.field_of("Mehrwertsteuer") == "vat" and A.field_of("Umsatzsteuer") == "vat"
    assert A.field_of("Zahlungsziel") is None and A.field_of("Zahlungsbedingungen") is None and A.field_of("Kündigung") is None


def test_the_amount_is_read_from_the_list_layout_and_from_the_equation_line():
    fx = _fx(LIST_LAYOUT, EQUATION_LAYOUT)
    r = _ask(fx, "d0", "Gesamtbetrag")
    assert "5.866,70" in r.text_de and "RE-2026-0001" in r.text_de and r.data["gross"] == 5866.70
    r = _ask(fx, "d1", "kostet insgesamt")
    assert "3.855,60" in r.text_de and r.sources == ["Dokument d1, Seite 1"]
    assert "3.240,00" in _ask(fx, "d1", "Nettobetrag").text_de and "615,60" in _ask(fx, "d1", "Mehrwertsteuer").text_de


def test_labels_with_typing_errors_are_read_only_if_the_amounts_add_up():
    typo = EQUATION_LAYOUT.replace("Summe netto", "Sume ntto").replace("Brutto", "Brtuto").replace("RECHNUNG", "RECNHUNG")
    r = _ask(_fx(typo), "d0", "Gesamtbetrag")
    assert "3.855,60" in r.text_de
    wrong = typo.replace("3.855,60", "3.955,60")  # the document does not add up: no number is stated as the answer
    assert "3.955,60" not in _ask(_fx(wrong), "d0", "Gesamtbetrag").text_de


def test_a_document_that_is_no_invoice_is_searched_as_before():
    contract = "Wartungsvertrag\nDie Kosten betragen 1.200,00 € netto im Jahr. Die Kündigungsfrist beträgt drei Monate."
    r = _ask(_fx(contract), "d0", "Kosten")
    assert r.data.get("invoice_field") is None and "Kosten betragen" in r.text_de


def test_the_reading_says_whether_the_amounts_agree():
    assert read_invoice(LIST_LAYOUT).amounts_ok is True
    assert read_invoice(LIST_LAYOUT.replace("5.866,70", "5.866,80")).amounts_ok is False
