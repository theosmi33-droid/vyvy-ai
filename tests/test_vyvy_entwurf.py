"""Statt einer Ablehnung der Entwurf mit markierten Stellen (vyvy_core/entwurf.py). Der Kern läuft wirklich, das Modell ist ein Ersatz mit festem Text; eigene Beispiele."""

import json

import pytest

from vyvy_core import acceptance as acc
from vyvy_core import dialog, entwurf
from vyvy_core import kern as K
from vyvy_core import verify as V
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import NichtVerbundeneDaten
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant

LEER = {"mails": {}, "docs": {}, "sheets": {}, "projects": {}}


def _gespraech(*antworten, art="daten"):
    """Ein Gespräch, in dem das Modell der Reihe nach diese Texte antwortet, jeden so oft, wie der Kern ihn in einem Zug verlangt."""
    jetzt = {"text": ""}
    d = NichtVerbundeneDaten()
    a = Assistant(Scripted(lambda msgs, schema=None, **k: json.dumps({"aktion": "antwort", "args": [], "art": art, "text": jetzt["text"]})), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    verlauf, reihe = [], iter(antworten)

    def frage(text, auswahl=""):
        jetzt["text"] = next(reihe)
        return dialog.antworte(a, acc.ANNA, text, LEER, modus="zentral", web=False, verlauf=verlauf, frist=60.0, auswahl=auswahl)

    return frage, verlauf


def test_ein_ungeprueftes_datum_steht_markiert_da_statt_einer_ablehnung():
    frage, verlauf = _gespraech("Die Lieferung an Frau Lohr ist am 17.03.2027 geplant, sie umfasst 12 Stühle.")
    a = frage("Fass zusammen: Frau Lohr bekommt 12 Stühle, die Lieferung kommt im März.")
    assert a.status == "partial" and a.trace["entwurf"] == "gezeigt"
    assert "am [nicht geprüft: 17.03.2027] geplant, sie umfasst 12 Stühle." in a.text and entwurf.SCHLUSS in a.text
    assert verlauf[-1]["content"] == a.text and "entwurf" not in a.trace["kern"]["zeiten"]


def test_ein_schreiben_mit_ungeprueftem_betrag_wird_angehalten():
    frage, _ = _gespraech("Sehr geehrte Frau Lohr,\n\nbitte überweisen Sie 1.384,20 Euro bis zum 15.01.2027.\n\nMit freundlichen Grüßen\n[Name]")
    a = frage("Schreib Frau Lohr eine Zahlungserinnerung für die 12 Stühle, Frist 15.01.2027.")
    assert a.trace["entwurf"] == "angehalten" and a.text.startswith(entwurf.ANGEHALTEN) and "1.384,20" not in a.text


def test_ein_schreiben_mit_ungeprueftem_tag_wird_markiert_gezeigt():
    frage, _ = _gespraech("Sehr geehrte Frau Lohr,\n\ndie 12 Stühle liefern wir am 17.03.2027.\n\nMit freundlichen Grüßen\n[Name]")
    a = frage("Schreib Frau Lohr, dass wir die 12 Stühle im März liefern.")
    assert a.trace["entwurf"] == "gezeigt" and "am [nicht geprüft: 17.03.2027]." in a.text


def test_in_einem_entwurf_ist_auch_eine_einstellige_angabe_markiert():
    frage, _ = _gespraech("1. Die 12 Stühle kommen am 17.03.2027 zwischen 9 und 11 Uhr.\n2. Der Aufbau dauert 3 Tage, dabei helfen 2 Personen.")
    a = frage("Fass zusammen: 12 Stühle, Lieferung im März, zwei Personen helfen.")
    assert a.text.startswith("1. Die 12 Stühle kommen am [nicht geprüft: 17.03.2027] zwischen [nicht geprüft: 9] und [nicht geprüft: 11] Uhr.\n2. Der Aufbau dauert [nicht geprüft: 3] Tage, dabei helfen 2 Personen."), a.text


def test_was_markiert_war_belegt_die_naechste_antwort_nicht():
    """Die erste Antwort zeigt einen ungeprüften Betrag markiert; „Schreib ihr das“ macht daraus keinen geprüften."""
    frage, _ = _gespraech("Die 12 Stühle kosten zusammen 1.384,20 Euro.", "Sehr geehrte Frau Lohr,\n\ndie 12 Stühle kosten 1.384,20 Euro.\n\nMit freundlichen Grüßen\n[Name]")
    erste = frage("Fass das Angebot für Frau Lohr zusammen: 12 Stühle.")
    assert "[nicht geprüft: 1.384,20 Euro]" in erste.text
    zweite = frage("Schreib ihr das bitte.")
    assert zweite.trace["entwurf"] == "angehalten" and "1.384,20" not in zweite.text


def test_bestaetigt_die_person_den_betrag_ist_er_belegt():
    brief = "Sehr geehrte Frau Lohr,\n\ndie 12 Stühle kosten 1.384,20 Euro.\n\nMit freundlichen Grüßen\n[Name]"
    frage, _ = _gespraech("Die 12 Stühle kosten zusammen 1.384,20 Euro.", brief)
    frage("Fass das Angebot für Frau Lohr zusammen: 12 Stühle.")
    a = frage("Die 1.384,20 Euro stimmen. Schreib ihr das bitte.")
    assert a.status == "answered" and a.text == brief


def test_eine_zahl_die_das_programm_als_falsch_kennt_wird_nicht_gezeigt():
    frage, _ = _gespraech("Das sind 18,50 Euro + 7 Euro = 24,50 Euro, fertig am 17.03.2027.")
    a = frage("Fass zusammen: Montag 18,50 Euro, Dienstag 7 Euro.")
    assert "entwurf" not in a.trace and "= 24,50" not in a.text


@pytest.mark.parametrize("text,zahlen,tage,soll", [
    ("Fällig am 29.12. und nochmal am 29.12.", ["29"], [], "Fällig am [nicht geprüft: 29.12.] und nochmal am [nicht geprüft: 29.12.]"),
    ("Das sind **1.250,50 €** je Monat, CHF 1'250.50 im Jahr.", ["1250.5"], [], "Das sind **[nicht geprüft: 1.250,50 €]** je Monat, [nicht geprüft: CHF 1'250.50] im Jahr."),
    ("Am 7. Jänner 2027 um 9 Uhr", [], ["2027-01-07"], "Am [nicht geprüft: 7. Jänner 2027] um 9 Uhr"),
    ("Schon [nicht geprüft: 48 Stück] und 48 Stück", ["48"], [], "Schon [nicht geprüft: 48 Stück] und [nicht geprüft: 48] Stück")])
def test_jede_stelle_wird_markiert(text, zahlen, tage, soll):
    kern = {"probleme": ["Angaben ohne Quelle: x"], "zeiten": {"entwurf": {"text": text, "zahlen": zahlen, "tage": tage}}}
    gezeigt, art = entwurf.zeige("", kern, "Fass das zusammen.", "2026-12-23")
    assert art == "gezeigt" and gezeigt == f"{soll}\n\n{entwurf.SCHLUSS}"


@pytest.mark.parametrize("frage,text,zahlen,probleme", [
    ("Fass das zusammen.", "Es sind viele.", ["48"], ["Angaben ohne Quelle: 48"]),  # nicht zu finden, also nicht zu markieren
    ("Fass das zusammen.", "Angebot A ist günstiger.", [], ["Das ist eine Rechnung mit Zahlen der Anfrage: nutze prozent oder rechne, nicht dein Wissen"]),
    ("Fass das zusammen.", "Es sind 48 Stück.", ["48"], ["Angaben ohne Quelle: 48", "Bedeutung: Freitag passt nicht zum 13.01.2027 (das ist ein Mittwoch)"]),
    ("Fass das zusammen.", "Es sind {=6*8} oder 48 Stück.", ["48"], ["Angaben ohne Quelle: 48"]),
    ("Wie lange ist die gesetzliche Kündigungsfrist in Deutschland?", "Sie beträgt 48 Tage.", ["48"], ["Angaben ohne Quelle: 48"]),
    ("Fass das zusammen.", " ".join(f"{n}" for n in range(20, 40)), [str(n) for n in range(20, 40)], ["Angaben ohne Quelle: 20"])])
def test_sonst_bleibt_es_bei_der_auskunft_des_kerns(frage, text, zahlen, probleme):
    assert entwurf.zeige("", {"probleme": probleme, "zeiten": {"entwurf": {"text": text, "zahlen": zahlen, "tage": []}}}, frage, "2026-12-23") is None


def test_ein_erfundenes_gespraech_steht_markiert_da():
    frage, _ = _gespraech("Sehr geehrte Frau Lohr,\n\nvielen Dank für das Vorstellungsgespräch. Leider haben wir uns anders entschieden.\n\nMit freundlichen Grüßen\n[Name]")
    a = frage("Schreib Frau Lohr eine Absage auf ihre Bewerbung.")
    assert "das [steht nicht im Auftrag: Vorstellungsgespräch]." in a.text and entwurf.SCHLUSS_UMSTAND in a.text and entwurf.SCHLUSS not in a.text


def test_ein_gekuerzter_verlauf_macht_aus_der_markierung_keine_quelle():
    lauf = K.Lauf("Schreib ihr das.", "2026-12-23", kontext="Es kostet [nicht geprüft: 1.384,20 Euro")
    assert V.angaben_ohne_quelle("Es kostet 1.384,20 Euro.", lauf) == ["Angaben ohne Quelle: 1.384,20"] and not V.angaben_ohne_quelle("Es kostet [nicht geprüft: 1.384,20 Euro].", lauf)
