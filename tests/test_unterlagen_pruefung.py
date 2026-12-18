"""Prüfungen der Unterlagen durch das Programm (Auftrag 18.12.2026): fortlaufende Stände, Abstimmungen gegen Anwesende, Vertragsfristen. Eigene, ausgedachte Daten."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vyvy_core import kern as K  # noqa: E402
from vyvy_core import unterlagen_pruefung as U  # noqa: E402

HEUTE = "2026-12-18"
KOPF = "Datum; Fahrzeug; Ziel; Start-km; End-km; Strecke (km); Storniert; Storno-Grund"


def _pool(*zeilen: str, titel: str = "Fahrten.csv") -> str:
    return f"[{titel}]\n" + "\n".join([KOPF, *zeilen])


def test_fortlaufende_staende_ohne_befund():
    p = _pool("01.03.2027; Golf; Ulm; 20.000,0; 20.040,0; 40,0; nein;", "02.03.2027; Golf; Bonn; 20.040,0; 20.100,0; 60,0; nein;", "03.03.2027; Golf; Kiel; 20.100,0; 20.110,0; 10,0; nein;")
    assert "fortlaufend, keine Lücke" in U.befunde("Prüfe bitte die Fahrten.", p, HEUTE)[0]


def test_luecke_ueberschneidung_falsche_strecke_und_storno():
    p = _pool("01.03.2027; Golf; Ulm; 20.000,0; 20.040,0; 40,0; nein;", "02.03.2027; Golf; Bonn; 20.090,0; 20.100,0; 10,0; nein;",
              "03.03.2027; Golf; Kiel; 20.095,0; 20.110,0; 20,0; nein;", "04.03.2027; Golf; Ulm; 20.110,0; 20.130,0; 20,0; ja; doppelt erfasst")
    t = U.befunde("Ist das Fahrtenbuch korrekt?", p, HEUTE)[0]
    assert "Lücke von 50 km zwischen Zeile 2 (Ende 20.040) und Zeile 3 (Anfang 20.090)" in t
    assert "Überschneidung: Zeile 4 beginnt bei 20.095, Zeile 3 endete bei 20.100" in t
    assert "Zeile 4: angegeben 20 km, aus den Ständen 15 km" in t
    assert "Zeile 5 ist storniert (doppelt erfasst)" in t


def test_endstand_unter_anfangsstand_und_staende_je_fahrzeug():
    p = _pool("01.03.2027; Golf; Ulm; 20.000,0; 19.990,0; 10,0; nein;", "01.03.2027; Passat; Ulm; 5.000,0; 5.020,0; 20,0; nein;", "02.03.2027; Passat; Bonn; 5.020,0; 5.030,0; 10,0; nein;")
    t = U.befunde("Prüfe das.", p, HEUTE)[0]
    assert "Zeile 2: Endstand 19.990 liegt unter dem Anfangsstand 20.000" in t and "Lücke" not in t and "Überschneidung" not in t


def test_ohne_pruefauftrag_oder_ohne_staende_nichts():
    p = _pool("01.03.2027; Golf; Ulm; 20.000,0; 20.040,0; 40,0; nein;", "02.03.2027; Golf; Bonn; 20.090,0; 20.100,0; 10,0; nein;")
    assert U.befunde("Fasse die Fahrten zusammen.", p, HEUTE) == []
    assert U.befunde("Prüfe die Liste.", "[Liste.csv]\nName; Ort; Betrag\nA; Ulm; 10\nB; Bonn; 20", HEUTE) == []


def test_abstimmung_mit_mehr_stimmen_als_anwesenden():
    p = "[Protokoll]\nVereinssitzung\nAnwesend: 3\nTOP 1: Beschluss Sommerfest\nAbstimmung: 4 Ja, 1 Nein, 0 Enthaltungen\nTOP 2\nAbstimmung: 2 Ja / 0 Nein / 1 Enthaltung"
    t = U.befunde("Stimmt das Protokoll?", p, HEUTE)[0]
    assert "5 Stimmen, aber nur 3 Personen anwesend" in t and "3 Stimmen bei 3 Anwesenden, möglich" in t
    assert U.befunde("Stimmt das Protokoll?", "[P]\nAnwesend (1):\nAbstimmung: 2 Ja / 0 Nein", HEUTE)[0].count("1 Person anwesend") == 1


def test_vertragsfristen_in_wochen_monaten_und_mit_verlaengerung():
    wochen = U.befunde("Lieferbeginn ist der 01.02.2027. Bis wann muss ich kündigen?", "[V]\nDie Mindestvertragslaufzeit endet 12 Monate nach Lieferbeginn. Danach verlängert er sich auf unbestimmte Zeit. Die Kündigungsfrist beträgt 4 Wochen.", HEUTE)[0]
    assert "endet am Montag, 31.01.2028" in wochen and "spätestens am Montag, 03.01.2028" in wochen and "unbestimmte Zeit" in wochen
    monate = U.befunde("Wann kann ich kündigen?", "[V]\nDer Vertrag beginnt am 01.04.2027 und hat eine Laufzeit von 24 Monaten. Er verlängert sich um jeweils 12 Monate, wenn er nicht mit einer Frist von drei Monaten zum Ende gekündigt wird.", HEUTE)[0]
    assert "endet am Samstag, 31.03.2029" in monate and "spätestens am Sonntag, 31.12.2028" in monate and "bis Sonntag, 31.03.2030" in monate
    tage = U.befunde("Kündigungsfrist?", "[V]\nVertragsbeginn 15.01.2027, Mindestlaufzeit 6 Monate, Kündigungsfrist 30 Tage zum Ende der Laufzeit.", HEUTE)[0]
    assert "endet am Mittwoch, 14.07.2027" in tage and "spätestens am Montag, 14.06.2027" in tage
    ohne = U.befunde("Wann endet der Vertrag?", "[V]\nMindestlaufzeit 12 Monate, Kündigungsfrist sechs Wochen zum Ende der Laufzeit.", HEUTE)[0]
    assert "ohne Beginn kein Datum" in ohne and "6 Wochen" in ohne


def test_der_kern_gibt_die_befunde_als_quelle_mit():
    gesehen = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "text": "Zwischen Zeile 2 und 3 fehlen 50 km."})

    pool = _pool("01.03.2027; Golf; Ulm; 20.000,0; 20.040,0; 40,0; nein;", "02.03.2027; Golf; Bonn; 20.090,0; 20.100,0; 10,0; nein;")
    r = K.loese(modell, "Prüfe das Fahrtenbuch auf Lücken.", HEUTE, pool=pool)
    assert "Lücke von 50 km" in gesehen[0] and r["status"] == "answered"


def test_abstimmungen_auch_in_einer_zeile_und_tabellen_nur_fuer_die_pruefung():
    p = "[P] Anwesend (2): Anna, Ben TOP 1 Abstimmung: 2 Ja / 0 Nein TOP 2 Abstimmung: 3 Ja, 1 Nein, 1 Enthaltung TOP 3 erledigt"
    t = U.befunde("Ist das Protokoll plausibel?", p, HEUTE)[0]
    assert "2 Stimmen bei 2 Anwesenden" in t and "5 Stimmen, aber nur 2 Personen" in t
    gesehen = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "text": "Es fehlen 50 km."})

    tab = "[Fahrten.csv]\n" + "\n".join([KOPF, "01.03.2027; Golf; Ulm; 20.000; 20.040; 40; nein;", "02.03.2027; Golf; Bonn; 20.090; 20.100; 10; nein;"])
    K.loese(modell, "Prüfe die Fahrten.", HEUTE, pruef_text=tab)
    assert "Lücke von 50 km" in gesehen[0] and "Unterlagen der Person" not in gesehen[0]  # the rows serve the check; the table itself takes its own way


def test_eine_antwort_aus_den_befunden_ist_kein_allgemeinwissen():
    """Live 18.12.2026: Edge nannte die Kündigungsfrist aus den Befunden, hielt die Antwort aber für Wissen; die Prüfung für „meine“ Angaben ohne Quelle lehnte sie ab."""
    gesehen = []

    def modell(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "Kündigen Sie spätestens am 03.01.2028; die Mindestlaufzeit endet am 31.01.2028."})

    text = "[V]\nDie Mindestvertragslaufzeit endet 12 Monate nach Lieferbeginn. Die Kündigungsfrist beträgt 4 Wochen."
    r = K.loese(modell, "Mein Lieferbeginn ist der 01.02.2027. Bis wann muss ich kündigen?", HEUTE, pruef_text=text)
    assert r["status"] == "answered" and "03.01.2028" in r["text"] and len(gesehen) == 1
    assert "Allgemeinwissen" not in r["text"]  # live 18.12.2026: the answer from the contract was marked as general knowledge
