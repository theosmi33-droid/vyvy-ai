"""Dateien für die Person (Word, Excel, Text): python-docx und openpyxl statt Eigenbau; der Inhalt ist Text, nie Code; nichts Erfundenes darf in eine Datei."""

import json
import sys
from pathlib import Path

import pytest

docx = pytest.importorskip("docx")
openpyxl = pytest.importorskip("openpyxl")

from vyvy_core import dateien as D  # noqa: E402
from vyvy_core import kern as K  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
HEUTE = "2026-12-16"


def test_a_word_document_has_headings_paragraphs_and_list_items(tmp_path):
    r = D.erzeuge("docx", "Brief", "# Betreff\n\nSehr geehrte Damen und Herren,\nbitte um Rückruf.\n\n- Punkt eins\n- Punkt zwei", tmp_path)
    assert r["name"] == "Brief.docx" and Path(r["pfad"]).parent == tmp_path and r["groesse"] > 0
    assert [(p.style.name, p.text) for p in docx.Document(r["pfad"]).paragraphs] == [("Heading 1", "Betreff"), ("Normal", "Sehr geehrte Damen und Herren,\nbitte um Rückruf."), ("List Bullet", "Punkt eins"), ("List Bullet", "Punkt zwei")]


def test_a_spreadsheet_has_numbers_in_german_austrian_and_swiss_notation_and_only_harmless_formulas(tmp_path):
    r = D.erzeuge("excel", "Angebot", "Position;Preis\nWartung;250,75\nTeile;1.599,90\nFranken;1'250.50\nSumme;=SUMME(B2:B3)\nBöse;=HYPERLINK(\"http://x\")\nMinus;-5,5", tmp_path)
    ws = openpyxl.load_workbook(r["pfad"]).active
    zellen = {(c.row, c.column): (c.value, c.data_type) for row in ws.iter_rows() for c in row}
    assert zellen[(2, 2)] == (250.75, "n") and zellen[(3, 2)] == (1599.9, "n") and zellen[(4, 2)] == (1250.5, "n") and zellen[(7, 2)] == (-5.5, "n")
    assert zellen[(5, 2)] == ("=SUM(B2:B3)", "f")  # the German name is written as the file format has it
    assert zellen[(6, 2)][1] == "s" and zellen[(6, 2)][0].startswith("=HYPERLINK")  # not a formula, a text


def test_a_file_name_has_no_path_never_overwrites_and_the_kind_and_size_are_limited(tmp_path):
    assert D.dateiname("../../etc/passwd", "txt") == "passwd.txt" and D.dateiname("..\\..\\Windows\\cmd.docx", "docx") == "cmd.docx" and D.dateiname(".bashrc", "txt") == "bashrc.txt"
    a, b = D.erzeuge("txt", "Notiz", "eins", tmp_path), D.erzeuge("txt", "Notiz", "zwei", tmp_path)
    assert (a["name"], b["name"]) == ("Notiz.txt", "Notiz (2).txt") and Path(a["pfad"]).read_text(encoding="utf-8") == "eins\n"
    for falsch in (("exe", "a", "x"), ("docx", "a", "  "), ("txt", "a", "x" * 1_000_001)):
        with pytest.raises(ValueError):
            D.erzeuge(*falsch, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Notiz (2).txt", "Notiz.txt"]  # nothing left behind by a refused request


def _chat(*schritte):
    it, gesehen = iter(schritte), []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append((schema["properties"]["aktion"]["enum"], [m["content"] for m in msgs]))
        return json.dumps(next(it))

    chat.gesehen = gesehen
    return chat


def test_the_core_writes_a_file_only_when_one_is_asked_for_and_says_so(tmp_path):
    frage = "Erstelle mir eine Excel-Datei mit den Positionen: Wartung 250 Euro, Ersatzteile 1.599 Euro."
    geschrieben = []

    def sink(art, name, inhalt):
        info = D.erzeuge(art, name, inhalt, tmp_path)
        geschrieben.append(info)
        return info

    chat = _chat({"aktion": "datei", "args": ["xlsx", "Angebot", "Position;Preis\nWartung;250\nErsatzteile;1.599"]}, {"aktion": "antwort", "art": "daten", "text": "Die Datei Angebot.xlsx steht zum Herunterladen bereit."})
    r = K.loese(chat, frage, HEUTE, dateien=sink)
    assert r["status"] == "answered" and [d["name"] for d in r["dateien"]] == ["Angebot.xlsx"] and (tmp_path / "Angebot.xlsx").is_file(), r
    assert "datei" in chat.gesehen[0][0]
    chat = _chat({"aktion": "antwort", "art": "wissen", "text": "Canberra."})
    K.loese(chat, "Wie heißt die Hauptstadt von Australien?", HEUTE, dateien=sink)
    assert chat.gesehen[0][0] == ["antwort"]  # no file tool without the request for one
    assert "datei" not in [w.name for w in K.registry(False)]  # and none in an environment that cannot write files


def test_a_file_must_not_carry_figures_that_no_source_and_no_calculation_gives(tmp_path):
    frage = "Erstelle mir eine Word-Datei mit dem Angebot: Wartung 250 Euro netto, dazu 19 Prozent Mehrwertsteuer."
    lauf = K.Lauf(anfrage=frage, heute=HEUTE)
    with pytest.raises(ValueError, match="Angaben ohne Quelle in der Datei: 777"):
        K.fuehre_aus("datei", ["docx", "Angebot", "Wartung 250 Euro, Ersatzteile 777 Euro"], lauf, dateien=lambda *a: pytest.fail("written although a figure is invented"))
    assert not lauf.dateien
    K.fuehre_aus("prozent", ["aufschlag", "250", "19", "brutto"], lauf)
    info = K.fuehre_aus("datei", ["docx", "Angebot", "Wartung 250 Euro, brutto 297,50 Euro"], lauf, dateien=lambda art, n, i: D.erzeuge(art, n, i, tmp_path))
    assert "Angebot.docx" in info and lauf.dateien[0]["art"] == "docx"


def test_an_answer_that_says_a_file_stands_ready_without_having_written_one_is_corrected():
    lauf = K.Lauf(anfrage="Erstelle mir eine Word-Datei mit dem Text Hallo.", heute=HEUTE)
    assert any("keine Datei erstellt" in p for p in K.pruefe("Die Datei Hallo.docx steht zum Herunterladen bereit.", lauf, "wissen"))
    assert not any("keine Datei" in p for p in K.pruefe("Ich kann hier keine Datei erstellen.", lauf, "wissen"))
    lauf.dateien.append({"name": "Hallo.docx"})
    assert not any("keine Datei" in p for p in K.pruefe("Die Datei Hallo.docx steht zum Herunterladen bereit.", lauf, "wissen"))


def test_a_file_asked_for_in_the_lab_reaches_the_person_as_a_download_and_nothing_else_does():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import cloud_lab as L
    from vyvy_core.llm import Scripted
    from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA

    schritte = iter([{"aktion": "datei", "args": ["docx", "Absage", "# Absage\n\nSehr geehrte Damen und Herren,\nleider kann ich den Termin am Montag nicht wahrnehmen."]},
                     {"aktion": "antwort", "art": "daten", "text": "Die Datei Absage.docx steht zum Herunterladen bereit."}])

    def chat(msgs, schema=None, **k):
        if schema is ROUTE_SCHEMA:
            return json.dumps({x: None for x in ROUTE_FIELDS} | {"tool": "none"})
        return json.dumps(next(schritte)) if schema and "aktion" in str(schema) else "x"

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": Scripted(chat)})
    sid = lab.current
    r = lab.ask("A", "Schreibe mir eine Absage für den Termin am Montag als Word-Datei.")
    assert [d["name"] for d in r["dateien"]] == ["Absage.docx"], r
    p = lab.datei_pfad(sid, "Absage.docx")
    assert p is not None and p.is_file() and oct(p.parent.parent.stat().st_mode & 0o777) == "0o700"
    assert "Absage" in docx.Document(str(p)).paragraphs[0].text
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


def test_a_table_written_as_a_list_still_becomes_a_table_with_a_real_sum(tmp_path):
    """Live 17.12.2026 (Codespace, Edge): "Erstelle mir eine Excel-Datei mit den Positionen: Wartung 250 Euro, Ersatzteile 1.599 Euro und eine Summenzeile" produced one text column
    ("- Wartung 250 Euro") and no sum. The model wrote a list; the tool reads it as the table that was meant."""
    assert D.tabellenzeilen("- Wartung 250 Euro\n- Ersatzteile 1.599 Euro\n- Summenzeile") == [["Wartung", "250"], ["Ersatzteile", "1.599"], ["Summenzeile", "=SUM(B1:B2)"]]
    assert D.tabellenzeilen("1. Miete: 1.200,50\n2) Strom 85\nGesamt =SUMME(oben)") == [["Miete", "1.200,50"], ["Strom", "85"], ["Gesamt", "=SUM(B1:B2)"]]
    r = D.erzeuge("xlsx", "Kosten", "Position;Betrag\nWartung;250\nErsatzteile;1.599\nSumme;=SUMME(oben)", tmp_path)
    ws = openpyxl.load_workbook(r["pfad"]).active
    assert [[c.value for c in row] for row in ws.iter_rows()] == [["Position", "Betrag"], ["Wartung", 250], ["Ersatzteile", 1599], ["Summe", "=SUM(B1:B3)"]]
    assert D.tabellenzeilen("Summe") == [["Summe"]]  # no row above: nothing to sum


def test_rows_that_a_small_model_runs_together_are_separated_again():
    """Live 17.12.2026 (Codespace, Edge, c422f382): the model wrote "Wartung;250;Ersatzteile;1.599;=SUMME(B2:B3)" as ONE line: one row of five cells. Label and figure are paired, the
    sum gets its own row; a normal row stays as it is. Given one line per argument (the tool's description now says so) the model has no reason to do it."""
    assert D.tabellenzeilen("Position;Betrag\nWartung;250;Ersatzteile;1.599;=SUMME(B2:B3)") == [["Position", "Betrag"], ["Wartung", "250"], ["Ersatzteile", "1.599"], ["Summe", "=SUMME(B2:B3)"]]
    assert D.tabellenzeilen("Wartung;250;Ersatzteile;1.599") == [["Wartung", "250"], ["Ersatzteile", "1.599"]]
    assert D.tabellenzeilen("Datum;Betrag;Konto\n01.12.2026;250;Bank") == [["Datum", "Betrag", "Konto"], ["01.12.2026", "250", "Bank"]]  # a real three-column table is untouched
    lauf = K.Lauf(anfrage="Erstelle mir eine Excel-Datei: Wartung 250 Euro, Ersatzteile 1.599 Euro.", heute=HEUTE)
    gesehen = []
    K.fuehre_aus("datei", ["xlsx", "Kosten", "Position;Betrag", "Wartung;250", "Ersatzteile;1.599", "Summe;=SUMME(oben)"], lauf, dateien=lambda art, n, i: gesehen.append(i) or {"name": "Kosten.xlsx", "art": art, "groesse": 5000})
    assert gesehen == ["Position;Betrag\nWartung;250\nErsatzteile;1.599\nSumme;=SUMME(oben)"]  # one row per argument
    gesehen.clear()
    K.fuehre_aus("datei", ["docx", "Brief", "# Betreff", "Sehr geehrte Damen und Herren,", "bitte um Rückruf."], K.Lauf(anfrage="Schreibe einen Brief als Word-Datei.", heute=HEUTE), dateien=lambda art, n, i: gesehen.append(i) or {"name": "Brief.docx", "art": art, "groesse": 5000})
    assert gesehen == ["# Betreff\n\nSehr geehrte Damen und Herren,\n\nbitte um Rückruf."]  # one paragraph per argument


def test_a_file_without_a_name_gets_one_from_its_content_and_no_row_is_mistaken_for_the_name(tmp_path):
    """Live 17.12.2026 (Codespace, Edge, 49f0c7d9): the model gave rows only; the first row became the file name ("Wartung_250.xlsx") and was lost from the table."""
    lauf = K.Lauf(anfrage="Erstelle mir eine Excel-Datei mit den Positionen: Wartung 250 Euro, Ersatzteile 1.599 Euro und eine Summenzeile.", heute=HEUTE)
    info = K.fuehre_aus("datei", ["xlsx", "Wartung;250", "Ersatzteile;1.599", "Summe;=SUMME(oben)"], lauf, dateien=lambda art, n, i: D.erzeuge(art, n, i, tmp_path))
    assert "Tabelle.xlsx" in info
    ws = openpyxl.load_workbook(tmp_path / "Tabelle.xlsx").active
    assert [[c.value for c in r] for r in ws.iter_rows()] == [["Wartung", 250], ["Ersatzteile", 1599], ["Summe", "=SUM(B1:B2)"]]
    gesehen = []
    K.fuehre_aus("datei", ["xlsx", "Kosten.xlsx", "Wartung;250"], lauf, dateien=lambda art, n, i: gesehen.append((n, i)) or {"name": n, "art": art, "groesse": 5000})
    assert gesehen == [("Kosten.xlsx", "Wartung;250")]  # a real file name is still taken
    assert D.vorschlag_name("docx", ["# Absage Termin Montag", "Text"]) == "Absage Termin Montag" and D.vorschlag_name("docx", ["Sehr geehrte Damen und Herren, leider"]) == "Sehr geehrte Damen und" and D.vorschlag_name("docx", [""]) == "Dokument"
