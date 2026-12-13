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


def _zugferd(world_seed=5):
    from vyvy_core import virtual_office as V
    from vyvy_core import virtual_office_files as F

    a, _ = V.build_pair(world_seed)
    files = F.materialize(a)
    path = next(p for p in files if p.endswith("_zugferd.pdf"))
    return a, files, path


def test_zugferd_pdf_carries_its_xml_and_the_amount_comes_from_both_parts():
    from vyvy_core import inputs

    a, files, path = _zugferd()
    ex = inputs.extract(files[path], path.split("/")[-1])
    inv = next(i for i in a["invoices"] if i["number"] in path)
    assert ex.structured["einvoice"]["syntax"] == "CII" and ex.structured["einvoice"]["number"] == inv["number"]
    assert len(ex.units) >= 2 and "eingebettete Rechnungsdaten" in ex.units[-1].ref
    ans = A.answer([u.text for u in ex.units], "Gesamtbetrag")
    assert ans is not None and ans.reading.gross == inv["gross"] / 100


def test_a_visible_amount_that_differs_from_the_embedded_one_is_not_stated():
    from vyvy_core import inputs

    a, files, path = _zugferd()
    inv = next(i for i in a["invoices"] if i["number"] in path)
    ex = inputs.extract(files[path], path.split("/")[-1])
    pages = [u.text for u in ex.units]
    shown = f"{inv['gross'] // 100:,}".replace(",", ".") + f",{inv['gross'] % 100:02d}"
    forged = [p.replace(shown, "9.999,99") if "eingebettet" not in p and shown in p else p for p in pages]
    assert forged != pages
    assert A.answer(forged, "Gesamtbetrag") is None  # two different totals in one document: nothing is stated, the passage search shows both


def test_the_same_invoice_in_pdf_and_zugferd_is_one_document():
    from vyvy_core import inputs

    a, files, path = _zugferd()
    number = next(i["number"] for i in a["invoices"] if i["number"] in path)
    plain = next((p for p in files if p == f"rechnungen/{number}.pdf"), None)
    if plain is None:
        return
    one = A.identity([u.text for u in inputs.extract(files[path], "a.pdf").units])
    two = A.identity([u.text for u in inputs.extract(files[plain], "b.pdf").units])
    assert one is not None and one == two


def test_the_words_of_the_request_decide_when_the_model_named_only_the_document():
    fx = _fx(LIST_LAYOUT)
    r = T.pdf_find(ANNA, fx, dt.date(2026, 12, 1), doc_id="d0", query="Rechnung RE-2026-0001", asked="Wie viel müssen wir laut Rechnung RE-2026-0001 zahlen?")
    assert "5.866,70" in r.text_de
    r2 = T.pdf_find(ANNA, fx, dt.date(2026, 12, 1), doc_id="d0", query="fällig", asked="Wann ist die Rechnung fällig und wie hoch ist sie?")
    assert r2.data.get("invoice_field") is None  # a due-date question stays a passage search


def test_an_identifier_in_the_request_picks_the_one_object_that_carries_it():
    from vyvy_core.semantics import identifier_object

    titles = {"d1": "RE-2026-0020", "d2": "RE-2026-0024", "d3": "Angebot Fuchs"}
    assert identifier_object("Was ist der Gesamtbetrag der Rechnung re-2026-0024?", titles) == "d2"
    assert identifier_object("Was ist der Gesamtbetrag der Rechnung RE-2026-0099?", titles) is None
    assert identifier_object("Zeig mir die Rechnung vom Oktober", titles) is None


def test_a_date_question_about_an_invoice_is_never_answered_with_the_amount():
    fx = _fx(LIST_LAYOUT)
    for asked in ("bis wann ist die rechnung re-2026-0001 zu zahlen", "Wann ist die Rechnung fällig?", "Zu welchem Zeitpunkt müssen wir zahlen?"):
        r = T.pdf_find(ANNA, fx, dt.date(2026, 12, 1), doc_id="d0", query="rechnung re-2026-0001", asked=asked)
        assert r.data.get("invoice_field") is None, asked


def test_xlsx_text_in_the_cell_itself_is_read_like_a_shared_string():
    from vyvy_core import inputs
    from vyvy_core import virtual_office_files as F

    ex = inputs.extract(F.xlsx([["Name", "Betrag"], ["Pruefmarke", 12.5]]), "p.xlsx")
    assert ex.tables["Tabelle1"] == [["Name", "Betrag"], ["Pruefmarke", "12.5"]]


def test_the_adapter_preflight_reads_every_format_back_and_names_a_missing_adapter(monkeypatch):
    import pytest

    from vyvy_core import adapter_check

    assert all(v["ok"] for v in adapter_check.require().values())
    monkeypatch.setattr(adapter_check.inputs, "extract", lambda data, name="": __import__("vyvy_core.inputs", fromlist=["x"]).Extraction("pdf", "adapter_missing", name, reason="pypdf fehlt") if name.endswith(".pdf") else __import__("vyvy_core.inputs", fromlist=["x"]).extract(data, name))
    with pytest.raises(adapter_check.AdapterMissing) as e:
        adapter_check.require()
    assert "pdf" in str(e.value)
