"""Mail attachments as documents and tables for the existing tools: authorisation by the mail, real format detection, safe extraction, several attachments, comparison across attachments."""

import json

from tests.test_vyvy_inputs import W, CT, xlsx, zipbytes

from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.attachments import AttachmentData
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant


def docx_text(*paras):
    body = f'<w:document xmlns:w="{W}"><w:body>' + "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paras) + "</w:body></w:document>"
    return zipbytes({"[Content_Types].xml": CT, "word/document.xml": body})


FILES = {
    "m1": [("Angebot_v1.docx", docx_text("Lieferung bis 15.01.2027.", "Preis 12.500,00 Euro netto.", "Kündigungsfrist drei Monate.")), ("Preise.xlsx", xlsx()), ("Notiz.csv", "Name;Betrag\nA;1.234,50\nB;100,00\n".encode())],
    "m2": [("Angebot_v2.docx", docx_text("Lieferung bis 31.01.2027.", "Preis 13.200,00 Euro netto.", "Kündigungsfrist drei Monate."))],
    "m3": [("Geheim.docx", docx_text("Fremdes Geheimnis 99.999 Euro."))],
    "m4": [("Verschluesselt.docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64), ("Bombe.docx", zipbytes({"[Content_Types].xml": CT, "word/document.xml": "x" * 3_000_000}))],
}


def _data():
    fx = FixtureData()
    fx.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "a@x.de", "subject": "Angebot Version 1", "body": "Anhang"}, "m2": {"tenant": "t1", "user": "anna", "from": "a@x.de", "subject": "Angebot Version 2", "body": "Anhang"},
                "m3": {"tenant": "t1", "user": "peter", "from": "p@x.de", "subject": "Peters Mail", "body": "Anhang"}, "m4": {"tenant": "t1", "user": "anna", "from": "b@x.de", "subject": "Kaputt", "body": "Anhang"}}
    return fx, AttachmentData(fx, lambda who, mail_id: FILES.get(mail_id, []))


def _ask(utterance, route, catalog):
    fx, data = _data()
    a = Assistant(Scripted(lambda m, s: json.dumps(route)), data, Policy({k: set(v) for k, v in GRANTS.items()}, data.owner_of), Ledger(), today=lambda: TODAY)
    return a.ask(ANNA, utterance, catalog)


def test_an_attachment_is_found_with_its_place_and_nothing_else_is_shown():
    fx, data = _data()
    ans = _ask("Was steht im Anhang Angebot_v1 zur Kündigungsfrist?", {"tool": "pdf_find", "doc_id": "m1#1", "query": "Kündigungsfrist"}, data.catalog(ANNA, ["m1"]))
    assert ans.status == "answered" and "drei Monate" in ans.text and "Dokument m1#1" in ans.sources[0]
    both = _ask("Was steht im Anhang zur Kündigungsfrist?", {"tool": "pdf_find", "doc_id": "m1#1", "query": "Kündigungsfrist"}, data.catalog(ANNA, ["m1", "m2"]))
    assert both.status == "abstained" and "Meinen Sie" in both.text  # two similar attachments: the person is asked, nothing is picked silently


def test_two_attachments_of_two_mails_are_compared_by_the_existing_tool():
    fx, data = _data()
    ans = _ask("Vergleiche die beiden Angebote", {"tool": "doc_compare", "doc_id": "m1#1", "doc_id2": "m2#1"}, data.catalog(ANNA, ["m1", "m2"]))
    assert ans.status == "answered" and "Datum 15.01.2027 → 31.01.2027" in ans.text and "Zahl 12.500 → 13.200" in ans.text and "Kündigungsfrist" not in ans.text


def test_a_table_attachment_is_summed_in_german_notation_and_a_csv_too():
    fx, data = _data()
    cat = data.catalog(ANNA, ["m1"])
    assert "m1#2" in cat["sheets"] and "m1#3" in cat["sheets"] and "m1#1" in cat["docs"]
    xl = _ask("Summe Betrag in der Preistabelle", {"tool": "sheet_sum", "sheet_id": "m1#2", "column": "Betrag"}, cat)
    assert xl.status == "answered" and "1.250,50" in xl.text
    csv = _ask("Summe Betrag in der Notiz", {"tool": "sheet_sum", "sheet_id": "m1#3", "column": "Betrag"}, cat)
    assert csv.status == "answered" and "1.334,50" in csv.text


def test_the_attachment_of_another_users_mail_is_not_readable_and_not_listed():
    fx, data = _data()
    assert data.document_pages(ANNA, "m3#1") is None and data.catalog(ANNA, ["m3"]) == {"docs": {}, "sheets": {}} and data.attachment_report(ANNA, "m3") == []
    ans = _ask("Was steht im Anhang von Peters Mail?", {"tool": "pdf_find", "doc_id": "m3#1", "query": "Geheimnis"}, {})
    assert "99.999" not in ans.text and ans.status in ("abstained", "refused")


def test_files_that_cannot_be_read_safely_are_not_offered_and_the_reason_is_named():
    fx, data = _data()
    rep = {a["name"]: a for a in data.attachment_report(ANNA, "m4")}
    assert not rep["Verschluesselt.docx"]["offered"] and rep["Verschluesselt.docx"]["reason"]
    assert not rep["Bombe.docx"]["offered"]
    assert data.document_pages(ANNA, "m4#1") is None and data.document_pages(ANNA, "m4#2") is None and data.catalog(ANNA, ["m4"]) == {"docs": {}, "sheets": {}}


def test_normal_documents_and_ids_without_a_hash_pass_through_to_the_partner_data_and_bad_ids_give_nothing():
    fx, data = _data()
    fx.docs = {"d1": {"tenant": "t1", "pages": ["Seite eins"]}}
    assert data.document_pages(ANNA, "d1") == ["Seite eins"] and data.owner_of("doc", "d1") == "t1" and data.owner_of("doc", "m1#1") == "t1"
    for bad in ("m1#0", "m1#9", "m1#", "#1", "m9#1", "m1#1#1"):
        assert data.document_pages(ANNA, bad) is None


def test_without_any_source_the_data_tool_is_not_offered_through_the_attachment_layer():
    """Live 18.12.2026: the attachment layer made an empty source look connected; a knowledge question went through the data tool (4 model calls, 58 s)."""
    schemas = []

    def modell(m, s):
        schemas.append(set(((s or {}).get("properties", {}).get("aktion") or {}).get("enum") or []))
        return json.dumps({"aktion": "antwort", "args": [], "weitere": [], "art": "wissen", "text": "Eine Gutschrift ist eine Abrechnung durch den Leistungsempfänger."})

    leer = AttachmentData(FixtureData(), lambda who, mail_id: [])
    a = Assistant(Scripted(modell), leer, Policy({k: set(v) for k, v in GRANTS.items()}, leer.owner_of), Ledger(), today=lambda: TODAY)
    a.kern(ANNA, "Erkläre mir kurz, was eine Gutschrift ist.", {}, zentral=True)
    assert schemas and "daten" not in schemas[0]
    fx, data = _data()
    b = Assistant(Scripted(modell), data, Policy({k: set(v) for k, v in GRANTS.items()}, data.owner_of), Ledger(), today=lambda: TODAY)
    b.kern(ANNA, "Welche Mails habe ich?", data.catalog(ANNA, ["m1"]), zentral=True)
    assert "daten" in schemas[-1]  # a real source (mails) keeps the data tool


def test_dateien_anderer_gespraeche_machen_keine_datenquelle():
    """Kontrast k23/k24 (18.12.2026): nach Uploads in früheren Gesprächen wurde jeder Wissensfrage das Datenwerkzeug angeboten (60 s, keine Antwort)."""
    schemas = []

    def modell(m, s):
        schemas.append(set(((s or {}).get("properties", {}).get("aktion") or {}).get("enum") or []))
        return json.dumps({"aktion": "antwort", "args": [], "weitere": [], "art": "wissen", "text": "Brutto ist vor Abzügen, netto danach."})

    fx = FixtureData()
    fx.docs = {"d1": {"tenant": "t1", "pages": ["Rechnung eines anderen Gesprächs"]}}
    a = Assistant(Scripted(modell), fx, Policy({k: set(v) for k, v in GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY)
    a.kern(ANNA, "Was ist der Unterschied zwischen Brutto und Netto bei einem Gehalt?", {"docs": {}, "sheets": {}, "mails": {}}, zentral=True)
    assert schemas and "daten" not in schemas[0]
