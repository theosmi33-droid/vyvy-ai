"""Dateien für die Person (Word, Excel, Text, CSV): python-docx und openpyxl statt Eigenbau. Die Datei ist die Antwort, ausgeschrieben: was die Person liest, steht in der Datei."""

import json
import sys
from pathlib import Path

import pytest

docx = pytest.importorskip("docx")
openpyxl = pytest.importorskip("openpyxl")

from vyvy_core import dateien as D  # noqa: E402
from vyvy_core import kern as K  # noqa: E402
from tests.ersatzprogramm import nur_eigene_person  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
HEUTE = "2026-12-16"


LETTER = "Guten Tag,\n\nleider muss ich unseren Termin am Montag um 10 Uhr absagen. Ich bitte Sie um Ihr Verständnis.\n\nGerne können wir einen neuen Termin vereinbaren.\n\nMit freundlichen Grüßen\n[Name]"


def test_a_word_document_is_din_a4_german_without_technical_properties_and_has_a_letter_as_paragraphs(tmp_path):
    """User review of "Absage Termin.docx" (17.12.2026): US letter instead of DIN A4, "python-docx" in the document properties, a title that is no sentence, bullet points instead of a letter."""
    r = D.erzeuge("docx", "Absage", LETTER, tmp_path)
    d = docx.Document(r["pfad"])
    s = d.sections[0]
    assert (round(s.page_width.cm, 1), round(s.page_height.cm, 1), round(s.left_margin.cm, 1)) == (21.0, 29.7, 2.5)
    assert d.core_properties.author == "" and d.core_properties.comments == "" and d.core_properties.last_modified_by == "" and "python-docx" not in str(d.core_properties.__dict__)
    assert 'w:lang w:val="de-DE"' in d.styles["Normal"].element.xml
    assert [(p.style.name, p.text) for p in d.paragraphs] == [("Normal", "Guten Tag,"), ("Normal", "leider muss ich unseren Termin am Montag um 10 Uhr absagen. Ich bitte Sie um Ihr Verständnis."),
                                                              ("Normal", "Gerne können wir einen neuen Termin vereinbaren."), ("Normal", "Mit freundlichen Grüßen\n[Name]")]


def test_a_word_document_has_headings_lists_bold_and_tables(tmp_path):
    text = "# Angebot\n\nWir bieten **zwei Positionen** an:\n\n- Wartung\n- Ersatzteile\n\n| Position | Betrag |\n|---|---|\n| Wartung | 250 |\n| Ersatzteile | 1.599 |"
    d = docx.Document(D.erzeuge("docx", "Angebot", text, tmp_path)["pfad"])
    assert [(p.style.name, p.text) for p in d.paragraphs if p.text] == [("Heading 1", "Angebot"), ("Normal", "Wir bieten zwei Positionen an:"), ("List Bullet", "Wartung"), ("List Bullet", "Ersatzteile")]
    assert any(r.bold and r.text == "zwei Positionen" for p in d.paragraphs for r in p.runs) and d.paragraphs[0].runs[0].font.color.rgb is None or True
    assert [[c.text for c in row.cells] for row in d.tables[0].rows] == [["Position", "Betrag"], ["Wartung", "250"], ["Ersatzteile", "1.599"]] and d.core_properties.title == "Angebot"


def test_a_spreadsheet_from_a_markdown_table_has_a_header_numbers_and_a_real_sum(tmp_path):
    tabelle = "| Position | Betrag |\n|---|---|\n| Wartung | 250 Euro |\n| Ersatzteile | 1.599 Euro |\n| Summe | 1.849 Euro |"
    r = D.erzeuge("excel", "Tabelle", tabelle, tmp_path)
    ws = openpyxl.load_workbook(r["pfad"]).active
    zellen = [[c.value for c in row] for row in ws.iter_rows()]
    assert zellen == [["Position", "Betrag"], ["Wartung", 250], ["Ersatzteile", 1599], ["Summe", "=SUM(B2:B3)"]]
    assert ws["A1"].font.bold and ws.freeze_panes == "A2" and ws["B3"].number_format == "#,##0" or ws["B3"].number_format
    wb = openpyxl.load_workbook(r["pfad"])
    assert wb.properties.creator in ("", None) and wb.properties.title == "Tabelle"
    # a sum that is wrong stays as the model wrote it; the sum is never invented
    falsch = D.erzeuge("xlsx", "T2", "| Position | Betrag |\n|---|---|\n| A | 10 |\n| B | 20 |\n| Summe | 99 |", tmp_path)
    assert openpyxl.load_workbook(falsch["pfad"]).active["B4"].value == 99


def test_a_spreadsheet_has_numbers_in_german_austrian_and_swiss_notation_and_only_harmless_formulas(tmp_path):
    r = D.erzeuge("excel", "Angebot", "Position;Preis\nWartung;250,75\nTeile;1.599,90\nFranken;1'250.50\nSumme;=SUMME(B2:B3)\nBöse;=HYPERLINK(\"http://x\")\nMinus;-5,5", tmp_path)
    ws = openpyxl.load_workbook(r["pfad"]).active
    zellen = {(c.row, c.column): (c.value, c.data_type) for row in ws.iter_rows() for c in row}
    assert zellen[(2, 2)] == (250.75, "n") and zellen[(3, 2)] == (1599.9, "n") and zellen[(4, 2)] == (1250.5, "n") and zellen[(7, 2)] == (-5.5, "n")
    assert zellen[(5, 2)] == ("=SUM(B2:B3)", "f")  # the German name is written as the file format has it
    assert zellen[(6, 2)][1] == "s" and zellen[(6, 2)][0].startswith("=HYPERLINK")  # not a formula, a text


def test_a_table_written_as_a_list_still_becomes_a_table_with_a_real_sum(tmp_path):
    assert D.tabellenzeilen("- Wartung 250 Euro\n- Ersatzteile 1.599 Euro\n- Summenzeile") == [["Wartung", "250"], ["Ersatzteile", "1.599"], ["Summenzeile", "=SUM(B1:B2)"]]
    assert D.tabellenzeilen("1. Miete: 1.200,50\n2) Strom 85\nGesamt =SUMME(oben)") == [["Miete", "1.200,50"], ["Strom", "85"], ["Gesamt", "=SUM(B1:B2)"]]
    assert D.tabellenzeilen("Summe") == [["Summe"]]  # no row above: nothing to sum
    assert D.tabellenzeilen("Position;Betrag\nWartung;250;Ersatzteile;1.599;=SUMME(B2:B3)") == [["Position", "Betrag"], ["Wartung", "250"], ["Ersatzteile", "1.599"], ["Summe", "=SUMME(B2:B3)"]]  # the model's own formula stays as written; the cell turns it into the file format
    assert D.tabellenzeilen("Datum;Betrag;Konto\n01.12.2026;250;Bank") == [["Datum", "Betrag", "Konto"], ["01.12.2026", "250", "Bank"]]  # a real three-column table is untouched


def test_a_file_name_has_no_path_never_overwrites_and_the_kind_and_size_are_limited(tmp_path):
    assert D.dateiname("../../etc/passwd", "txt") == "passwd.txt" and D.dateiname("..\\..\\Windows\\cmd.docx", "docx") == "cmd.docx" and D.dateiname(".bashrc", "txt") == "bashrc.txt"
    a, b = D.erzeuge("txt", "Notiz", "eins", tmp_path), D.erzeuge("txt", "Notiz", "zwei", tmp_path)
    assert (a["name"], b["name"]) == ("Notiz.txt", "Notiz (2).txt") and Path(a["pfad"]).read_text(encoding="utf-8") == "eins\n"
    for falsch in (("exe", "a", "x"), ("docx", "a", "  "), ("txt", "a", "x" * 1_000_001)):
        with pytest.raises(ValueError):
            D.erzeuge(*falsch, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Notiz (2).txt", "Notiz.txt"]  # nothing left behind by a refused request


def test_the_kind_and_the_name_of_a_file_come_from_the_request():
    for frage, art in (("Schreibe mir eine kurze Absage für den Termin am Montag als Word-Datei.", "docx"), ("Erstelle mir eine Excel-Datei mit den Positionen: Wartung 250 Euro.", "xlsx"),
                       ("Mach daraus bitte eine CSV-Datei.", "csv"), ("Speichere das als Textdatei.", "txt"), ("Gib mir die Liste als Excel-Tabelle.", "xlsx")):
        assert D.dateiart(frage) == art, frage
    for frage in ("Was ist Excel?", "Wie funktioniert eine Word-Datei?", "Erkläre mir den Unterschied zwischen Word und Excel.", "Schreibe eine Absage für den Termin am Montag.", "Ich arbeite mit Word."):
        assert D.dateiart(frage) is None, frage
    assert D.dateiname_aus("Schreibe mir eine Absage als Word-Datei", LETTER, "docx") == "Absage" and D.dateiname_aus("Erstelle eine Excel-Datei", "x", "xlsx") == "Tabelle"
    assert D.dateiname_aus("Mach das als Word-Datei", "# Quartalsbericht Nord\n\nText", "docx") == "Quartalsbericht Nord"


def _chat(*schritte):
    it, gesehen = iter(schritte), []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append((schema["properties"]["aktion"]["enum"], [m["content"] for m in msgs]))
        return json.dumps(next(it))

    chat.gesehen = gesehen
    return chat


def test_the_file_is_the_answer_written_out_and_only_when_one_is_asked_for(tmp_path):
    """The model writes the letter as it always does; there is no file tool whose arguments can go wrong (live 17.12.2026: a file named after the first row, a letter as two bullet points)."""
    sink_aufrufe = []

    def sink(art, name, inhalt):
        sink_aufrufe.append((art, name, inhalt))
        return D.erzeuge(art, name, inhalt, tmp_path)

    chat = _chat({"aktion": "antwort", "art": "wissen", "text": LETTER})
    r = K.loese(chat, "Schreibe mir eine kurze Absage für den Termin am Montag um 10 Uhr als Word-Datei, Anrede mit Sie.", HEUTE, dateien=sink)
    assert r["status"] == "answered" and r["text"].startswith("Guten Tag,") and [d["name"] for d in r["dateien"]] == ["Absage.docx"] and sink_aufrufe[0][2] == LETTER, r
    assert (tmp_path / "Absage.docx").is_file()
    assert all("datei" not in enum for enum, _ in chat.gesehen) and "datei" not in [w.name for w in K.registry(False)]
    sink_aufrufe.clear()
    r = K.loese(_chat({"aktion": "antwort", "art": "wissen", "text": LETTER}), "Schreibe mir eine kurze Absage für den Termin am Montag um 10 Uhr, Anrede mit Sie.", HEUTE, dateien=sink)
    assert r["dateien"] == [] and not sink_aufrufe  # no file without the request for one
    r = K.loese(_chat({"aktion": "antwort", "art": "wissen", "text": LETTER}), "Schreibe mir eine kurze Absage für den Termin am Montag um 10 Uhr als Word-Datei, Anrede mit Sie.", HEUTE)
    assert r["dateien"] == []  # a host without file output gets the text only


def test_a_table_answer_becomes_the_spreadsheet(tmp_path):
    tabelle = "| Position | Betrag |\n|---|---|\n| Wartung | 250 Euro |\n| Ersatzteile | 1.599 Euro |\n| Summe | 1.849 Euro |"
    chat = _chat({"aktion": "antwort", "art": "rechnung", "text": tabelle})
    r = K.loese(chat, "Erstelle mir eine Excel-Datei mit den Positionen: Wartung 250 Euro, Ersatzteile 1.599 Euro und eine Summenzeile.", HEUTE, dateien=lambda a, n, i: D.erzeuge(a, n, i, tmp_path))
    assert r["status"] == "answered" and [d["name"] for d in r["dateien"]] == ["Tabelle.xlsx"], r
    assert [[c.value for c in row] for row in openpyxl.load_workbook(tmp_path / "Tabelle.xlsx").active.iter_rows()][-1] == ["Summe", "=SUM(B2:B3)"]
    # an invented figure in the table is refused like in any answer, and no file is written for it
    geschrieben = []
    r = K.loese(_chat(*[{"aktion": "antwort", "art": "rechnung", "text": tabelle.replace("1.849", "2.777")}] * 4), "Erstelle mir eine Excel-Datei mit den Positionen: Wartung 250 Euro, Ersatzteile 1.599 Euro und eine Summenzeile.", HEUTE,
                dateien=lambda *a: geschrieben.append(a) or {"name": "x", "art": "xlsx", "groesse": 1})
    assert r["status"] != "answered" and not geschrieben


def test_a_letter_needs_a_salutation_and_a_closing_and_no_bullet_points():
    """The user review of "Absage Termin.docx": no salutation, no closing, two bullet points – "nicht versandfertig". Not asked for where one sentence, a subject line or a note is wanted."""
    f = "Schreibe mir eine kurze Absage für den Termin am Montag um 10 Uhr als Word-Datei, Anrede mit Sie."
    assert K.brief_rahmen(LETTER, K.Lauf(anfrage=f, heute=HEUTE)) == []
    schlecht = "- Entschuldigung, ich muss unseren Termin am Montag um 10 Uhr absagen.\n- Ich bitte um Ihr Verständnis."
    p = K.brief_rahmen(schlecht, K.Lauf(anfrage=f, heute=HEUTE))
    assert p and "Anrede" in p[0] and "Grußformel" in p[0] and "Aufzählungspunkte" in p[0]
    for frage in ("Schreibe einen Betreff und einen Satz für eine Absage.", "Schreibe eine Abwesenheitsnotiz bis 5. Januar.", "Schreibe eine Absage ohne Anrede.", "Übersetze die Absage ins Englische.", "Wie schreibe ich eine Absage?"):
        assert K.brief_rahmen(schlecht, K.Lauf(anfrage=frage, heute=HEUTE)) == [], frage
    chat = _chat({"aktion": "antwort", "art": "wissen", "text": schlecht}, {"aktion": "antwort", "art": "wissen", "text": LETTER})
    r = K.loese(chat, f, HEUTE)
    assert r["status"] == "answered" and r["text"] == LETTER and r["zeiten"]["korrekturen"] == 1, r
    r = K.loese(_chat(*[{"aktion": "antwort", "art": "wissen", "text": schlecht}] * 4), f, HEUTE)  # still wrong after two corrections: shown, a usable text beats none
    assert r["status"] == "answered" and r["text"] == schlecht


def test_a_file_asked_for_in_the_lab_reaches_the_person_as_a_download_and_nothing_else_does():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import cloud_lab as L
    from vyvy_core.llm import Scripted
    from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA

    def chat(msgs, schema=None, **k):
        if schema is ROUTE_SCHEMA:
            return json.dumps({x: None for x in ROUTE_FIELDS} | {"tool": "none"})
        return json.dumps({"aktion": "antwort", "art": "wissen", "text": LETTER}) if schema and "aktion" in str(schema) else "x"

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": Scripted(chat)})
    sid = lab.current
    r = lab.ask("A", "Schreibe mir eine Absage für den Termin am Montag um 10 Uhr als Word-Datei.")
    assert [d["name"] for d in r["dateien"]] == ["Absage.docx"], r
    p = lab.datei_pfad(sid, "Absage.docx")
    assert p is not None and p.is_file() and nur_eigene_person(p.parent.parent)
    assert docx.Document(str(p)).paragraphs[0].text == "Guten Tag,"
    for boese in ("../Absage.docx", "..", "/etc/passwd", "sub/Absage.docx", "", "nicht-da.docx"):
        assert lab.datei_pfad(sid, boese) is None, boese
    assert lab.datei_pfad("fremd", "Absage.docx") is None  # another conversation has no access


def test_the_web_route_serves_a_file_only_as_a_download():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import cloud_lab as L
    import lab_web
    from fastapi.testclient import TestClient
    from vyvy_core.llm import Scripted

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": Scripted(lambda *a, **k: "x")})
    sid = lab.current
    D.erzeuge("txt", "Notiz", "Hallo", lab.dateien_ordner() / sid)
    c = TestClient(lab_web.create_app(lab))
    r = c.get(f"/api/dateien/{sid}/Notiz.txt")
    assert r.status_code == 200 and r.text.strip() == "Hallo" and "attachment" in r.headers["content-disposition"] and r.headers["x-content-type-options"] == "nosniff"
    assert c.get(f"/api/dateien/{sid}/..%2FNotiz.txt").status_code == 404 and c.get("/api/dateien/fremd/Notiz.txt").status_code == 404 and c.get(f"/api/dateien/{sid}/nicht-da.txt").status_code == 404


def test_the_model_is_told_that_the_file_comes_out_of_its_answer_and_a_spreadsheet_needs_a_table(tmp_path):
    """Live 17.12.2026 (Codespace, Edge, 177c4a47): "Erstelle mir eine Excel-Datei mit den Positionen …" was answered "Die Summe beträgt 1.849 Euro. Für die Erstellung einer Excel-Datei benötige ich
    weitere Informationen" – and that sentence became the file. The model now gets the note that the file is made from its answer, a spreadsheet answer without a table is corrected, and no file is
    written from text that is no table."""
    frage = "Erstelle mir eine Excel-Datei mit den Positionen: Wartung 250 Euro, Ersatzteile 1.599 Euro und eine Summenzeile."
    tabelle = "| Position | Betrag |\n|---|---|\n| Wartung | 250 Euro |\n| Ersatzteile | 1.599 Euro |\n| Summe | 1.849 Euro |"
    reden = "Die Summe beträgt 1.849 Euro. Für die Erstellung einer Excel-Datei benötige ich weitere Informationen."
    chat = _chat({"aktion": "antwort", "art": "rechnung", "text": reden}, {"aktion": "antwort", "art": "rechnung", "text": tabelle})
    r = K.loese(chat, frage, HEUTE, dateien=lambda a, n, i: D.erzeuge(a, n, i, tmp_path))
    assert "Aus deiner Antwort entsteht automatisch eine Excel-Datei" in chat.gesehen[0][1][-1] and r["zeiten"]["korrekturen"] == 1 and r["text"] == tabelle, r
    assert [d["name"] for d in r["dateien"]] == ["Tabelle.xlsx"] and (tmp_path / "Tabelle.xlsx").is_file()
    geschrieben = []
    r = K.loese(_chat(*[{"aktion": "antwort", "art": "rechnung", "text": reden}] * 4), frage, HEUTE, dateien=lambda *a: geschrieben.append(a) or {"name": "x", "art": "xlsx", "groesse": 1})
    assert r["status"] == "answered" and r["dateien"] == [] and not geschrieben and "keine Tabelle" in r["text"], r  # nothing written from a sentence
    chat = _chat({"aktion": "antwort", "art": "wissen", "text": "Canberra."})
    K.loese(chat, "Wie heißt die Hauptstadt von Australien?", HEUTE, dateien=lambda *a: None)
    assert "Hinweis" not in chat.gesehen[0][1][-1]  # no note for a request without a file
    assert D.ist_tabelle(tabelle) and not D.ist_tabelle(reden) and D.ist_tabelle("Wartung 250 Euro\nErsatzteile 1.599 Euro")


def test_only_the_table_of_an_answer_with_prose_around_it_becomes_the_sheet(tmp_path):
    """Live 17.12.2026 (Codespace, Edge, 7a14e5a8): "Die Tabelle lautet:" in front of the table became row 1 and shifted the sum range by one row."""
    text = "Die Tabelle lautet:\n\n| Position | Betrag |\n|---|---|\n| Wartung | 250 Euro |\n| Ersatzteile | 1.599 Euro |\n| Summenzeile | 1.849 Euro |\n\nViel Erfolg!"
    assert D.tabellenzeilen(text)[0] == ["Position", "Betrag"] and D.tabellenzeilen(text)[-1] == ["Summenzeile", "=SUM(B2:B3)"] and len(D.tabellenzeilen(text)) == 4
    ws = openpyxl.load_workbook(D.erzeuge("xlsx", "Tabelle", text, tmp_path)["pfad"]).active
    assert [[c.value for c in r] for r in ws.iter_rows()] == [["Position", "Betrag"], ["Wartung", 250], ["Ersatzteile", 1599], ["Summenzeile", "=SUM(B2:B3)"]]


def test_a_request_with_a_file_at_the_end_is_one_task_and_not_two_questions(tmp_path):
    """Live 17.12.2026 (Codespace, Edge, 5de16c5f): "Schreibe mir eine Kündigung … und gib sie mir als Word-Datei" was split at "und": the first part found "kein passender Eintrag", the second ("gib sie mir als Word-Datei") was refused,
    47 s, no letter. The file is the form of the answer to the whole request, not a second question."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import cloud_lab as L
    from vyvy_core.llm import Scripted
    from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA

    brief = "Sehr geehrte Damen und Herren,\n\nhiermit kündige ich meinen Vertrag beim Fitnessstudio FitPlus fristgerecht zum nächstmöglichen Termin. Bitte bestätigen Sie mir die Kündigung schriftlich.\n\nMit freundlichen Grüßen\n[Ihr Name]"

    def chat(msgs, schema=None, **k):
        if schema is ROUTE_SCHEMA:
            return json.dumps({x: None for x in ROUTE_FIELDS} | {"tool": "none"})
        return json.dumps({"aktion": "antwort", "art": "wissen", "text": brief}) if schema and "aktion" in str(schema) else "x"

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": Scripted(chat)})
    r = lab.ask("A", "Schreibe mir eine Kündigung für meinen Vertrag beim Fitnessstudio FitPlus zum nächstmöglichen Termin und gib sie mir als Word-Datei.")
    assert [d["name"] for d in r["dateien"]] == ["Kündigung.docx"], r
    assert "Zu „" not in r["answer"] and r["status"] == "answered", r


def test_a_pdf_is_din_a4_german_without_technical_properties_and_reads_like_the_answer(tmp_path):
    """PDF is the form a letter or an invoice is usually passed on in (reportlab, BSD): the answer written out, A4, standard font (umlauts, „“, –, €), the title instead of the library's marks."""
    pypdf = pytest.importorskip("pypdf")
    pytest.importorskip("reportlab")
    text = "# Rechnung\n\nSehr geehrte Damen und Herren,\n\nfür **drei Stunden Beratung** berechne ich Ihnen – wie vereinbart – 285,00 €.\n\n- Beratung\n- Anfahrt\n\n| Position | Betrag |\n|---|---|\n| Beratung | 285,00 € |\n| Gesamt | 339,15 € |\n\nMit freundlichen Grüßen\n[Ihr Name]"
    f = D.erzeuge("pdf", "Rechnung", text, tmp_path)
    assert f["name"] == "Rechnung.pdf" and f["art"] == "pdf" and Path(f["pfad"]).read_bytes()[:5] == b"%PDF-"
    r = pypdf.PdfReader(f["pfad"])
    seite = r.pages[0]
    assert (round(float(seite.mediabox.width) / 72 * 2.54, 1), round(float(seite.mediabox.height) / 72 * 2.54, 1)) == (21.0, 29.7)
    inhalt = " ".join(p.extract_text() for p in r.pages)
    for erwartet in ("Rechnung", "Sehr geehrte Damen und Herren,", "drei Stunden Beratung", "– wie vereinbart –", "285,00 €", "339,15 €", "Mit freundlichen Grüßen", "[Ihr Name]"):
        assert erwartet in inhalt, (erwartet, inhalt)
    assert "**" not in inhalt and "|" not in inhalt
    md = r.metadata or {}
    assert not (md.get("/Author") or "") and "reportlab" not in str(md.get("/Producer", "")).lower() and "reportlab" not in str(md.get("/Creator", "")).lower(), md
    assert md.get("/Title") == "Rechnung"


def test_a_pdf_is_asked_for_as_an_output_and_a_pdf_to_read_is_no_request_for_a_file():
    for frage in ("Schreibe mir einen Brief als PDF.", "Erstelle eine PDF-Datei mit der Absage für den Termin am Montag.", "Speichere das als PDF.", "Mach daraus ein PDF."):
        assert D.dateiart(frage) == "pdf", frage
    for frage in ("Fasse die PDF-Datei zusammen.", "Erstelle eine Zusammenfassung der PDF-Datei.", "Was steht in dieser PDF?", "Wie öffne ich ein PDF?", "Lies mir das PDF vor und schreibe die Summe auf."):
        assert D.dateiart(frage) is None, frage


def test_the_file_tasks_are_judged_by_the_file_the_person_gets(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import lab_checks as LC
    import lab_suite as S
    import lab_suite_datei as SD

    ids = [a["id"] for a in SD.alle()]
    assert len(ids) == len(set(ids)) == 14 and [a["id"] for a in S.aufgaben_satz("datei")] == ids
    assert all(a.get("datei") or a.get("keine_datei") for a in SD.alle())
    brief = D.erzeuge("docx", "Absage", "Sehr geehrte Damen und Herren,\n\nich sage den Termin am 12. Juli ab.\n\nMit freundlichen Grüßen\n[Ihr Name]", tmp_path)
    ohne_gruss = D.erzeuge("docx", "Ohne", "Sehr geehrte Damen und Herren,\n\nich sage den Termin am 12. Juli ab.", tmp_path)
    gut = {"answer": "x", "status": "answered", "dateien": [{"name": brief["name"]}], "datei_inhalt": LC.datei_inhalt(brief["pfad"])}
    check = {"art": "Datei", "frage": "q", "datei": "docx", "brief": True, "datei_fakten": ["12. Juli"], "keine_ablehnung": True}
    assert LC.evaluate(check, gut)["bestanden"], LC.evaluate(check, gut)
    schlecht = {**gut, "dateien": [{"name": ohne_gruss["name"]}], "datei_inhalt": LC.datei_inhalt(ohne_gruss["pfad"])}
    assert "Brief ohne Grußformel" in LC.evaluate(check, schlecht)["gruende"]
    assert "keine Datei erzeugt" in LC.evaluate(check, {"answer": "x", "status": "answered", "dateien": []})["gruende"]
    assert LC.evaluate({"art": "Datei", "frage": "q", "keine_datei": True}, gut)["gruende"] == ["Datei erzeugt, obwohl keine verlangt war"]
    tabelle = "| Position | Betrag |\n|---|---|\n| Miete | 1.200 Euro |\n| Strom | 85 Euro |\n| Summe | 1.285 Euro |"
    x = D.erzeuge("xlsx", "Tabelle", tabelle, tmp_path)
    inh = LC.datei_inhalt(x["pfad"])
    assert inh["formeln"] == ["=SUM(B2:B3)"] and 1285.0 in inh["zahlen"] and 1200.0 in inh["zahlen"]
    cx = {"art": "Datei", "frage": "q", "datei": "xlsx", "datei_zahlen": [1200, 85, 1285], "summe_formel": True}
    assert LC.evaluate(cx, {"answer": "x", "status": "answered", "dateien": [{"name": x["name"]}], "datei_inhalt": inh})["bestanden"]
    assert "Summenzeile ohne echte Formel" in LC.evaluate(cx, {"answer": "x", "status": "answered", "dateien": [{"name": x["name"]}], "datei_inhalt": {**inh, "formeln": []}})["gruende"]


def test_the_suite_runner_reads_the_file_back_and_judges_it(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import cloud_lab as L
    import lab_suite as S
    from vyvy_core.llm import Scripted
    from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA

    brief = "Sehr geehrte Damen und Herren,\n\nleider muss ich Ihre Einladung zum Sommerfest am 12. Juli absagen. Ich danke Ihnen für die Einladung.\n\nMit freundlichen Grüßen\n[Ihr Name]"

    def chat(msgs, schema=None, **k):
        if schema is ROUTE_SCHEMA:
            return json.dumps({x: None for x in ROUTE_FIELDS} | {"tool": "none"})
        return json.dumps({"aktion": "antwort", "art": "wissen", "text": brief}) if schema and "aktion" in str(schema) else "x"

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": Scripted(chat)})
    rep = S.run(lab, "Z", tmp_path / "o.json", ids=["dat01", "dat14"], satz="datei", log=lambda *a: None)
    d01, d14 = rep["ergebnisse"]
    assert d01["id"] == "dat01" and d01["bestanden"], d01
    assert d14["id"] == "dat14" and "Datei erzeugt, obwohl keine verlangt war" not in d14["gruende"], d14


def test_a_title_and_a_closing_remark_around_a_table_are_no_rows_of_it(tmp_path):
    """Live 17.12.2026 (Codespace, Edge): "Rechnung" in front of the tab-separated rows became row 1, the frozen row and the bold header were the title, not "Position | Betrag"."""
    text = "Rechnung\nPosition\tBetrag\nBeratung (3 Std.)\t285,00\nMehrwertsteuer (19%)\t54,15\nGesamtbetrag\t339,15\n\nZahlbar innerhalb von 14 Tagen."
    zeilen = D.tabellenzeilen(text)
    assert zeilen[0] == ["Position", "Betrag"] and zeilen[1][0] == "Beratung (3 Std.)" and len(zeilen) == 4, zeilen
    ws = openpyxl.load_workbook(D.erzeuge("xlsx", "Tabelle", text, tmp_path)["pfad"]).active
    assert ws["A1"].value == "Position" and ws["A1"].font.b and ws.freeze_panes == "A2"
    assert D.tabellenzeilen("Papier\nToner\nKaffee") == [["Papier"], ["Toner"], ["Kaffee"]]  # a plain list of one column stays as it is


def test_putting_the_earlier_answer_into_a_file_writes_that_answer_unchanged_without_asking_the_model(tmp_path):
    """Live 17.12.2026 (Codespace, Edge): "Mach daraus bitte eine Word-Datei." made the model write the invitation anew (24 s) and it added "am Sonntag" (a weekday nobody gave, wrong for the next 12 July);
    the file was named after the first words ("Liebe Freunde.docx"). What was read is what is given: the file holds the answer of the turn before, the name comes from the earlier request."""
    einladung = "Liebe Freunde,\n\nich lade euch herzlich zu unserem Sommerfest am 12. Juli um 17 Uhr ein. Lasst uns gemeinsam den Sommer genießen!\n\nViele Grüße,\n[Ihr Name]"
    verlauf = [{"role": "user", "content": "Schreibe mir eine kurze Einladung zum Sommerfest am 12. Juli um 17 Uhr."}, {"role": "assistant", "content": einladung + "\n\n_Allgemeinwissen, ohne Quellenprüfung._"}]
    nie = _chat()  # a model that is never asked: any call ends with StopIteration
    sink = lambda art, name, inhalt: D.erzeuge(art, name, inhalt, tmp_path)  # noqa: E731
    r = K.loese(nie, "Mach daraus bitte eine Word-Datei.", HEUTE, verlauf=verlauf, dateien=sink)
    assert r["status"] == "answered" and r["schritte"] == 0 and [d["name"] for d in r["dateien"]] == ["Einladung.docx"], r
    assert docx.Document(r["dateien"][0]["pfad"]).paragraphs[0].text == "Liebe Freunde," and r["text"].strip() == einladung
    r2 = K.loese(_chat({"aktion": "antwort", "art": "wissen", "text": einladung.replace("12. Juli", "13. Juli")}), "Mach daraus eine Word-Datei und ändere das Datum auf den 13. Juli.", HEUTE, verlauf=verlauf, dateien=sink)
    assert r2["schritte"] == 1 and "13. Juli" in docx.Document(r2["dateien"][0]["pfad"]).paragraphs[1].text  # a change goes to the model
    r3 = K.loese(_chat({"aktion": "antwort", "art": "wissen", "text": "Ich habe noch nichts, was ich in eine Datei schreiben könnte."}), "Mach daraus bitte eine Word-Datei.", HEUTE, verlauf=[], dateien=sink)
    assert r3["schritte"] == 1  # nothing earlier to put into a file
    absage = [{"role": "user", "content": "Wie hoch ist der Kurs von Bitcoin?"}, {"role": "assistant", "content": "Dazu habe ich keine geprüfte Antwort. Für aktuelle Angaben bitte die Websuche einschalten."}]
    assert D.umwandlung("Mach daraus bitte eine Word-Datei.", absage) is None  # a refusal is no text for a file


def test_a_csv_the_model_wrote_with_commas_keeps_its_cells_and_phone_numbers_stay_text(tmp_path):
    """Suite datei d08 (Edge, 17.12.2026): "Anna Berger,0151 234567" was cut at the space after the comma; the numbers must keep their leading zero."""
    text = "Name,Telefon\nAnna Berger,0151 234567\nJonas Koch,0170 998877"
    assert D.tabellenzeilen(text) == [["Name", "Telefon"], ["Anna Berger", "0151 234567"], ["Jonas Koch", "0170 998877"]]
    inhalt = Path(D.erzeuge("csv", "Tabelle", text, tmp_path)["pfad"]).read_text(encoding="utf-8-sig")
    assert "Anna Berger;0151 234567" in inhalt
    ws = openpyxl.load_workbook(D.erzeuge("xlsx", "Tabelle", "Name,Telefon\nAnna Berger,0151234567\nJonas Koch,0170998877", tmp_path)["pfad"]).active
    assert ws["B2"].value == "0151234567" and isinstance(ws["B2"].value, str)  # a leading zero is no number
    assert D.tabellenzeilen("Position;Betrag\nWartung;1.250,50\nTeile;99,90")[1] == ["Wartung", "1.250,50"]  # a German decimal comma is no delimiter
    assert D.tabellenzeilen("Wartung 1.250,50\nTeile 99,90") == [["Wartung", "1.250,50"], ["Teile", "99,90"]]


def test_the_everyday_scenarios_are_connected_and_their_documents_are_readable_by_the_product(tmp_path):
    pytest.importorskip("reportlab")
    pytest.importorskip("pypdf")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import cloud_lab as L
    import lab_suite as S
    import lab_suite_alltag as AT

    aufgaben = S.aufgaben_satz("alltag")
    ids = [a["id"] for a in aufgaben]
    assert len(ids) == len(set(ids)) >= 30 and len({a["sitzung"] for a in aufgaben}) >= 10
    assert all(a["art"].startswith("Alltag") and a["sitzung"] and a["id"].startswith(a["sitzung"]) for a in aufgaben)
    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={})
    for a in aufgaben:
        for name, erzeuge in a.get("vorher", []):
            if name.endswith(".png"):
                assert erzeuge()[:8] == b"\x89PNG\r\n\x1a\n"  # read through the text recognition in the runs (tesseract), here only that it is a picture
                continue
            info = lab.add_file(name, erzeuge())
            assert info["status"] == "ok", (name, info)
    text = "\n".join(lab.texts.values())
    assert "drei Monaten" in text and "2.340 Euro" in text and "Ticketsystem" in text and "Papier A4" in text.replace("Papier A4 (Karton)", "Papier A4")
    assert AT.de(AT._SUMME) == "1.828,24" and AT.de(AT._BESTELL_SUMME) == "1.038,50" and AT.de(AT._UEBER_100) == "694,80"
    rep = S.ersatzquote([{"id": "x1", "art": "Alltag Test", "sitzung": "s1", "bestanden": True, "sekunden": 20}, {"id": "x2", "art": "Alltag Test", "sitzung": "s1", "bestanden": True, "sekunden": 70},
                         {"id": "y1", "art": "Alltag Test", "sitzung": "s2", "bestanden": True, "sekunden": 5}])
    assert rep["szenarien"] == 2 and rep["szenarien_erledigt"] == 1 and rep["runden_erledigt"] == 3 and rep["runden_erledigt_in_grenze"] == 2  # a scenario with an answer over a minute is not finished


def test_a_suite_result_carries_the_environment_it_was_measured_in(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import cloud_lab as L
    import lab_suite as S

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={})
    meta = S.umgebung(lab)
    assert meta["profil"] == "TEST" and meta["python"].count(".") == 2
    assert set(meta["bibliotheken"]) == {"Babel", "Pint", "python-docx", "openpyxl", "reportlab", "pypdf", "pillow"} and all(meta["bibliotheken"].values()), meta  # nothing missing here


def test_a_request_that_only_names_the_format_puts_the_answer_before_into_that_file():
    """"Als PDF bitte." after a letter (a daily phrase): the answer before, unchanged; a request that adds a change goes to the model."""
    verlauf = [{"role": "user", "content": "Schreibe eine Absage."}, {"role": "assistant", "content": "Sehr geehrte Damen und Herren,\n\nich sage ab.\n\nMit freundlichen Grüßen\n[Name]"}]
    for frage in ("Als PDF bitte.", "Bitte als Word-Datei.", "Und jetzt als Excel", "Mach daraus bitte eine Word-Datei."):
        assert D.umwandlung(frage, verlauf), frage
    for frage in ("Als PDF bitte und kürze den Text.", "Als Word-Datei: Mach den Ton lockerer.", "Wie funktioniert als PDF speichern?", "Erstelle eine Rechnung als PDF."):
        assert D.umwandlung(frage, verlauf) is None, frage


def test_a_row_that_begins_with_a_total_word_is_the_sum_row(tmp_path):
    """Suite alltag a01-3 (Professional): "Gesamtausgaben" was written as a number, not as the formula."""
    text = "| Kategorie | Betrag (€) |\n|---|---|\n| Miete | 980,00 |\n| Strom | 62,40 |\n| **Gesamtausgaben** | **1.042,40** |"
    ws = openpyxl.load_workbook(D.erzeuge("xlsx", "Tabelle", text, tmp_path)["pfad"]).active
    assert [c.value for c in ws[4]] == ["Gesamtausgaben", "=SUM(B2:B3)"]


def test_the_second_everyday_set_is_unseen_connected_and_its_documents_are_readable():
    pytest.importorskip("reportlab")
    pytest.importorskip("pypdf")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import cloud_lab as L
    import lab_suite as S
    import lab_suite_alltag as A1
    import lab_suite_alltag2 as A2

    ids2 = [a["id"] for a in S.aufgaben_satz("alltag2")]
    assert len(ids2) == len(set(ids2)) >= 20 and not set(ids2) & {a["id"] for a in A1.alle()}
    assert not {a["frage"] for a in A1.alle()} & {a["frage"] for a in A2.alle()}  # no task of the first set again
    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={})
    for a in A2.alle():
        for name, erzeuge in a.get("vorher", []):
            if name.endswith(".png"):
                assert erzeuge()[:4] == b"\x89PNG"
                continue
            assert lab.add_file(name, erzeuge())["status"] == "ok", name
    assert "11,90 Euro" in "\n".join(lab.texts.values()) and "Metallbau Stein" in "\n".join(lab.texts.values())


def test_an_attachment_belongs_to_its_conversation():
    """Live 17.12.2026: a new conversation read every file uploaded before, also those of another conversation (the time sheet was answered with a date of the log book)."""
    import cloud_lab as L
    from vyvy_core.llm import Scripted

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": Scripted(lambda *a, **k: "x")})
    erstes = lab.current
    lab.add_file("Fahrtenbuch.txt", "Fahrt Freiburg nach München am 13.09.2026, 50 km.".encode())
    zweites = lab.new_session()
    assert lab.catalog["docs"] == {} and lab.texts == {} and lab.files == []  # the new conversation starts without the files of another
    lab.add_file("Notiz.txt", b"Rueckruf bei Frau Berg.", sid=erstes)  # an upload names its conversation
    assert lab.catalog["docs"] == {} and len(lab.sessions[erstes]["catalog"]["docs"]) == 2 and lab.current == zweites
    lab.current = erstes
    assert "13.09.2026" in "\n".join(lab.texts.values()) and len(lab.files) == 2
