"""Was erst aus Frage und Dateien zusammen folgt, rechnet der Dienst, bevor das Modell antwortet. Eigene Dateien; der Modellserver ist der Ersatz aus test_vyvy_dienst, heute ist der 23.12.2026."""

import datetime as dt
import io
import json

import docx
import openpyxl
import pytest
from test_vyvy_dienst import modell  # noqa: F401
from test_vyvy_programmwissen import _frage, _lade, _mit_dienst

from vyvy_core import dienst as D
from vyvy_core import entwurf


@pytest.fixture(autouse=True)
def _heute(monkeypatch):
    monkeypatch.setattr(D, "heute", lambda: dt.date(2026, 12, 23))


def _docx(*absaetze):
    d, b = docx.Document(), io.BytesIO()
    for z in absaetze:
        d.add_paragraph(z)
    d.save(b)
    return b.getvalue()


def _xlsx(*zeilen):
    w, b = openpyxl.Workbook(), io.BytesIO()
    for z in zeilen:
        w.active.append(z)
    w.save(b)
    return b.getvalue()


RECHNUNG = _docx("Rechnung RG-77 vom 02.12.2026", "Lieferung 6 Regale, Gesamtbetrag 1.310,00 EUR")
BESTELLUNG = _docx("Auftragsbestätigung AB-12 vom 20.11.2026", "Zahlungsziel: 21 Tage ab Rechnungsdatum")


def _gelesen(modell):  # noqa: F811
    return json.dumps(modell.bodies, ensure_ascii=False)


def test_das_zahlungsziel_steht_in_der_einen_das_rechnungsdatum_in_der_anderen_datei(modell, tmp_path):  # noqa: F811
    def ablauf(url, s):
        _lade(url, s, "rechnung.docx", RECHNUNG)
        _lade(url, s, "bestellung.docx", BESTELLUNG)
        _frage(url, s, "Bis wann müssen wir das zahlen?")

    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    text = _gelesen(modell)
    assert "21 Tage ab Rechnungsdatum 02.12.2026 ist Mittwoch, 23.12.2026" in text and text.count("Zahlungsziel (vom Programm gerechnet)") == 1


def test_die_folgefrage_meint_den_tag_aus_der_frage_davor(modell, tmp_path):  # noqa: F811
    vertrag = _docx("Mietvertrag Lager", "Beide Seiten kündigen mit einer Frist von zwei Monaten zum Ende eines Monats.")

    def ablauf(url, s):
        _lade(url, s, "lager.docx", vertrag)
        _frage(url, s, "Wenn wir am 11. Januar kündigen, wann sind wir raus?")
        modell.bodies.clear()
        _frage(url, s, "Dann schreib das bitte dem Vermieter.")

    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    assert "Mittwoch, 31.03.2027" in _gelesen(modell)


@pytest.mark.parametrize("frage", ["Was ist davon überfällig und wie viel ist das zusammen?", "Was ist überfällig?"])
def test_ueberfaellige_posten_einer_liste_mit_summe(modell, tmp_path, frage):  # noqa: F811
    liste = _xlsx(["Nr", "Kunde", "Offen", "Fällig"], ["R1", "Holzer", 210.5, "15.12.2026"], ["R2", "Beck", 99, "05.01.2027"], ["R3", "Auer", 1300, "01.11.2026"], ["R4", "Cordes", 0, "01.10.2026"])

    def ablauf(url, s):
        _lade(url, s, "posten.xlsx", liste)
        _frage(url, s, frage)

    _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    text = _gelesen(modell).replace("\\n", " ")
    assert "R3, Auer: offen 1.300,00, fällig am 01.11.2026; R1, Holzer: offen 210,50, fällig am 15.12.2026. Zusammen 1.510,50 in 2 Posten." in text and "Cordes: offen" not in text


def test_der_entwurf_kommt_ueber_den_dienst_mit_markierter_stelle(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "Die Lieferung mit 6 Regalen kommt am 19.04.2027."

    def ablauf(url, s):
        return _frage(url, s, "Fass zusammen: Die Lieferung mit 6 Regalen kommt im April.")

    d = _mit_dienst(modell, tmp_path, ablauf)
    assert d["status"] == "partial" and d["text"] == f"Die Lieferung mit 6 Regalen kommt am [nicht geprüft: 19.04.2027].\n\n{entwurf.SCHLUSS}"


def test_die_rollen_der_mitgeschickten_nachricht_erreichen_das_modell_auch_in_der_folgefrage(modell, tmp_path):  # noqa: F811
    nachricht = "Hallo Frau Brandl,\nkommen Sie am 14.01. zur Abnahme?\nGrüße\nTheres Imhof, Bauleitung"

    def ablauf(url, s):
        _frage(url, s, "sag ihr bitte ab", auswahl=nachricht)
        modell.bodies.clear()
        _frage(url, s, "halt, doch zusagen!")

    _mit_dienst(modell, tmp_path, ablauf)
    assert "Theres Imhof an Frau Brandl gerichtet" in _gelesen(modell)


def test_unter_vielen_dateien_gibt_es_keine_teilsumme_und_doppelte_verhindern_nichts(modell, tmp_path):  # noqa: F811
    """Vier Listen, das Modell liest selbst eine davon: „insgesamt“ darf dann keine Summe dieser einen sein. Dieselbe Rechnung zweimal hochgeladen ist weiter eine Rechnung."""
    liste = _xlsx(["Kunde", "Offen", "Fällig"], ["Holzer", 210.5, "15.12.2026"], ["Auer", 1300, "01.11.2026"])
    lesen = {"content": "", "tool_calls": [{"id": "a", "type": "function", "function": {"name": "buerodatei", "arguments": json.dumps({"auftrag": json.dumps({"aktion": "xlsx_lesen", "datei": "l1.xlsx"})})}}]}

    def viele(url, s):
        for i in range(1, 5):
            _lade(url, s, f"l{i}.xlsx", liste)
        modell.skript = [lesen, {"content": "Das kann ich nicht sagen."}]
        _frage(url, s, "Was ist insgesamt überfällig?")

    _mit_dienst(modell, tmp_path, viele, nativ=True)
    assert "Holzer" in _gelesen(modell) and "vom Programm gerechnet" not in _gelesen(modell)
    modell.bodies.clear()
    zahlbar = _docx("Rechnung RG-77 vom 02.12.2026", "Zahlbar innerhalb von 21 Tagen ohne Abzug")

    def doppelt(url, s):
        _lade(url, s, "a.docx", zahlbar)
        _lade(url, s, "b.docx", zahlbar)
        _frage(url, s, "Bis wann müssen wir das zahlen?")

    _mit_dienst(modell, tmp_path / "2", doppelt, nativ=True)
    assert _gelesen(modell).count("Zahlungsziel (vom Programm gerechnet)") == 1


ROH = "Die Frist muss gerechnet werden.\n\n<tool_call>\n<function=zeit>\n<parameter=zeitpunkt>\n31.03.2029\n</parameter>\n</function>\n</tool_call>"


@pytest.mark.parametrize("antwort", [ROH, "{\"aktion\": \"zeit\", \"args\": [\"1\"]}", "Der letzte Tag ist der 13.08.2027."])
def test_liefert_das_modell_nichts_brauchbares_steht_da_was_das_programm_gerechnet_hat(modell, tmp_path, antwort):  # noqa: F811
    vertrag = _docx("Mietvertrag Lager", "Beide Seiten kündigen mit einer Frist von zwei Monaten zum Ende eines Monats.")
    modell.antwort_text = antwort

    def ablauf(url, s):
        _lade(url, s, "lager.docx", vertrag)
        modell.skript = [{"content": antwort}] * 8
        return _frage(url, s, "Wenn wir am 11. Januar kündigen, wann sind wir raus?")

    d = _mit_dienst(modell, tmp_path, ablauf, nativ=True)
    assert d["status"] == "partial" and "Mittwoch, 31.03.2027" in d["text"] and "tool_call" not in d["text"] and "aktion" not in d["text"], d["text"]


def test_ohne_datei_steht_der_ratenplan_da_wenn_das_modell_scheitert(modell, tmp_path):  # noqa: F811
    modell.antwort_text = "{\"aktion\": \"zeit\"}"
    d = _mit_dienst(modell, tmp_path, lambda url, s: _frage(url, s, "900 Euro in 3 Raten ab 1.2."))
    assert d["status"] == "partial" and "01.03.2027: 300,00 Euro" in d["text"], d["text"]
