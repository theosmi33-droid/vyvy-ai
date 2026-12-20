"""Ein Werkzeug-Entscheider (kern.werkzeuge_fuer) und eine Wegetabelle (dialog.WEGE): dasselbe Verhalten wie vorher, jetzt an je einer Stelle."""

import datetime as dt
import json

import pytest

from vyvy_core import dialog as DL
from vyvy_core import kern as K
from vyvy_core import tools as T

HEUTE = "2026-12-19"
VOLL = K.registry(False, False, False)


def namen(ws):
    return {w.name for w in ws}


def test_der_befund_eines_arbeitstags_nimmt_rechner_zeit_und_kalender_weg_aber_nicht_antwort():
    frage = "Ich habe heute von 09:10 bis 17:55 gearbeitet, davon 35 Minuten Pause. Wie viele Minuten Arbeitszeit sind das?"
    ohne = namen(K.werkzeuge_fuer(VOLL, frage, ""))
    mit = namen(K.werkzeuge_fuer(VOLL, frage, "", "Prüfung eines Arbeitstags aus den Angaben (vom Programm gerechnet): 490 Minuten"))
    assert {"zeit", "datum"} & ohne and not ({"zeit", "datum", "rechne", "prozent"} & mit)


def test_ein_befund_ohne_eigene_rechenabsicht_nimmt_nur_den_rechner_weg():
    frage = "Wie lang ist die Kündigungsfrist laut Vertrag am 03.01.2028?"
    mit = namen(K.werkzeuge_fuer(VOLL, frage, "", "Kündigungsfrist 4 Wochen"))
    assert not ({"rechne", "prozent"} & mit)
    rechnung = "Rechne 980 Euro plus 19 Prozent Umsatzsteuer, was kostet das brutto?"
    assert {"rechne", "prozent"} <= namen(K.werkzeuge_fuer(VOLL, rechnung, "", "Kündigungsfrist 4 Wochen"))  # die Anfrage rechnet selbst: der Rechner bleibt


def test_ohne_befund_bleibt_alles_wie_vor_der_umstellung():
    for frage in ("Wie heißt die Hauptstadt von Australien?", "Was ist 15 Prozent von 980 Euro?", "Wann ist 3 Wochen nach dem 12.01.2027?"):
        assert namen(K.werkzeuge_fuer(VOLL, frage, "")) == namen(K.werkzeuge_fuer(VOLL, frage, "", ""))


def test_lauf_rechner_folgt_dem_endgueltigen_werkzeugsatz():
    gesehen = []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(schema["properties"]["aktion"]["enum"])
        return json.dumps({"aktion": "antwort", "args": [], "text": "Die Arbeitszeit ohne Pause beträgt 490 Minuten."})

    K.loese(chat, "Ich habe heute von 09:10 bis 17:55 gearbeitet, davon 35 Minuten Pause. Wie viele Minuten Arbeitszeit sind das?", HEUTE)
    assert gesehen[0] == ["antwort"]


# ---- Wegetabelle: Vergleich mit der früheren Kette aus if/elif/elif ----
class Stand:
    def today(self):
        return dt.date(2026, 12, 19)


def frueher(assistant, utterance, modus, nur_system):
    if modus != "aus" and not DL._SCHREIBT.match(utterance) and (T.reminder_intent(utterance) or T.action_intent(utterance) == "nicht_unterstuetzt"):
        nur_system, modus = True, "aus"
    elif modus != "aus" and not nur_system and (T.fast_route(utterance, assistant.today()) or {}).get("tool") in T.TOOLS:
        nur_system, modus = True, "aus"
    elif modus == "zentral" and not nur_system and DL._EIGENE_DATEN_FRAGE.search(utterance) and DL._FRAGE.search(utterance) and not DL._SCHREIBT.match(utterance):
        modus = "ergaenzend"
    return nur_system, modus


SAETZE = [
    "Erinnere mich morgen an den Anruf bei Herrn Meier", "Schreibe eine Erinnerung an einen Kunden wegen der Rechnung", "Wann ist morgen mein Werkstatttermin?", "Welche Aufgaben sind überfällig?",
    "Was ist 15 Prozent von 980 Euro?", "Wie viele Stunden habe ich diese Woche gearbeitet?", "Schick Frau Berger eine Mail mit dem Angebot", "Trag den Termin am Montag um 10 Uhr ein",
    "Wie heißt die Hauptstadt von Australien?", "Zeig meine Termine am Freitag", "Wie viel Urlaub steht mir zu?", "Formuliere einen Brief an die Hausverwaltung", "Welche Mails habe ich von Herrn Huber?",
    "Und meine Aufgaben?", "Lösche meine Termine", "Wie lang ist die Kündigungsfrist?",
]


@pytest.mark.parametrize("modus", ["zentral", "ergaenzend", "aus"])
@pytest.mark.parametrize("nur_system", [False, True])
def test_die_wegetabelle_entscheidet_wie_die_fruehere_kette(modus, nur_system):
    for satz in SAETZE:
        ns, m, regel = DL.waehle_weg(Stand(), satz, modus, nur_system)
        assert (ns, m) == frueher(Stand(), satz, modus, nur_system), satz
        if not regel:
            assert (ns, m) == (nur_system, modus), satz  # ohne Regel bleibt alles, wie es war


def test_jede_regel_der_tabelle_hat_einen_namen_und_wird_von_einem_satz_getroffen():
    getroffen = {DL.waehle_weg(Stand(), s, m, False)[2] for s in SAETZE for m in ("zentral", "ergaenzend", "aus")}
    assert {r.name for r in DL.WEGE} <= getroffen | {""}, {r.name for r in DL.WEGE} - getroffen


def test_eine_leere_antwort_des_modells_gilt_nicht_als_antwort_sondern_wird_korrigiert():
    """service-check 50608348560: HTTP 200, Status answered, leerer Text. Jetzt: eine Korrektur, dann der Text; bleibt er leer, ist es keine beantwortete Anfrage."""
    schritte = []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        schritte.append(msgs[-1]["content"])
        return json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "" if len(schritte) == 1 else "Der 3. Oktober 2026 ist ein Samstag und der Tag der Deutschen Einheit."})

    r = K.loese(chat, "Welcher Wochentag ist der 3. Oktober 2026?", HEUTE)
    assert r["status"] == "answered" and "Samstag" in r["text"] and "Die Antwort ist leer" in schritte[1]

    immer_leer = K.loese(lambda *a, **k: json.dumps({"aktion": "antwort", "args": [], "art": "wissen", "text": "  "}), "Welcher Wochentag ist der 3. Oktober 2026?", HEUTE)
    assert not (immer_leer["status"] == "answered" and not immer_leer["text"].strip())
