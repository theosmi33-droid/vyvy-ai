"""Korrektur einer Menge, wenn die frühere Rechnung der eigene Ausdruck des Modells war (P1, Eigentümer 19.12.2026): das Programm nimmt Menge, Einzelpreis und Steuersatz aus den Worten der Person,
rechnet neu und hält den früheren Betrag als ersetzt fest. Die Beträge dieses Tests stehen nirgends im Produktcode und in keinem Messsatz; das Modell ist durch ein Skript ersetzt."""

import json
from decimal import Decimal

from vyvy_core import geschuetzt as G
from vyvy_core import kern as K
from vyvy_core import unterlagen_pruefung as U

HEUTE = "2026-12-19"


def skript(*schritte):
    it, gesehen = iter(schritte), []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append([m["content"] for m in msgs])
        s = next(it)
        return s if isinstance(s, str) else json.dumps({"args": [], "text": "", **s})

    chat.gesehen = gesehen
    return chat


def _verlauf(frage: str, ausdruck: str, korrekturen: tuple[str, ...] = ()):
    """Ein Gespräch, dessen erste Antwort der eigene Ausdruck des Modells war (kein Prozentwerkzeug)."""
    lauf = K.Lauf(frage, HEUTE, kontext=frage)
    K.fuehre_aus("rechne", ["gesamtbetragbrutto", ausdruck], lauf)
    verlauf = [{"role": "user", "content": frage}, {"role": "assistant", "content": "x", "rechenlog": lauf.rechenlog}]
    for k in korrekturen:
        verlauf += [{"role": "user", "content": k}, {"role": "assistant", "content": "y", "rechenlog": []}]
    return verlauf


def _korrigiere(frage: str, ausdruck: str, korrektur: str, vorher: tuple[str, ...] = ()):
    verlauf = _verlauf(frage, ausdruck, vorher)
    lauf = K.Lauf(korrektur, HEUTE, kontext=frage + "\nx")
    return K.rechenkorrektur(korrektur, verlauf, lauf), lauf


def test_eine_neue_menge_wird_aus_den_worten_der_person_neu_gerechnet_auch_wenn_das_modell_falsch_ausdrueckte():
    frage = "Wir bieten sechs Positionen zu je 85 Euro netto an, dazu 19 Prozent Umsatzsteuer. Wie hoch ist der Betrag brutto?"
    text, lauf = _korrigiere(frage, "(6 * 85 + 6 * 85) * (1 + 19/100)", "Korrektur: es sind acht Positionen.")  # der Ausdruck des Modells war falsch (doppelt gezählt)
    w = G.ableiten(lauf)
    assert (w["gesamt_netto"].betrag, w["steuer"].betrag, w["gesamt_brutto"].betrag) == (Decimal("680.00"), Decimal("129.20"), Decimal("809.20"))
    assert (w["vorher_gesamt_netto"].betrag, w["vorher_gesamt_brutto"].betrag) == (Decimal("510.00"), Decimal("606.90")) and not w["vorher_gesamt_brutto"].gilt
    assert "Menge von 6 auf 8" in text and "809,20" in text


def test_franken_mit_dezimalem_steuersatz_und_ein_satz_mit_doch():
    text, lauf = _korrigiere("Ich brauche eine Offerte über vier Positionen zu je 240 Franken netto, dazu 8,1 Prozent MWST. Wie hoch ist der Betrag brutto?", "(4 * 240) * 1.081",
                             "Korrektur: es sind nur drei Positionen.")
    assert G.ableiten(lauf)["gesamt_brutto"].betrag == Decimal("778.32") and G.ableiten(lauf)["gesamt_brutto"].waehrung == "CHF", text


def test_stueck_mit_a_preis_und_oesterreichischer_steuer():
    text, lauf = _korrigiere("Bitte rechne zehn Stück à 12,50 Euro netto, dazu 20 Prozent USt. Was kostet das brutto?", "10 * 12.5 * 1.2", "Es sind doch zwölf Stück.")
    assert G.ableiten(lauf)["gesamt_brutto"].betrag == Decimal("180.00"), text


def test_eine_zweite_korrektur_rechnet_von_der_zuletzt_genannten_menge_aus():
    frage = "Wir bieten drei Positionen zu je 110 Euro netto an, dazu 19 Prozent Umsatzsteuer. Wie hoch ist der Betrag brutto?"
    text, lauf = _korrigiere(frage, "(3 * 110) * 1.19", "Korrektur: es sind sechs Positionen.", vorher=("Korrektur: es sind vier Positionen.",))
    w = G.ableiten(lauf)
    assert w["gesamt_brutto"].betrag == Decimal("785.40") and w["vorher_gesamt_brutto"].betrag == Decimal("523.60"), text  # vorher: vier, nicht drei


def test_nichts_wird_geraten_bei_brutto_preis_zwei_preisen_oder_ohne_steuerbezug():
    for frage in ("Wir bieten drei Positionen zu je 119 Euro brutto an, dazu 19 Prozent Umsatzsteuer. Wie hoch ist der Betrag?",
                  "Wir bieten drei Positionen zu je 100 Euro netto und eine zu je 40 Euro netto an, dazu 19 Prozent Umsatzsteuer. Wie hoch ist der Betrag?",
                  "Wir bieten drei Positionen zu je 100 Euro netto an, dazu 19 Prozent Aufschlag. Wie hoch ist der Betrag?"):
        text, lauf = _korrigiere(frage, "(3 * 100) * 1.19", "Korrektur: es sind fünf Positionen.")
        assert "Menge von" not in text and not G.ableiten(lauf).get("vorher_gesamt_brutto"), frage


def test_die_gleiche_menge_ist_keine_korrektur():
    text, _ = _korrigiere("Wir bieten drei Positionen zu je 100 Euro netto an, dazu 19 Prozent Umsatzsteuer. Wie hoch ist der Betrag?", "(3 * 100) * 1.19", "Korrektur: es sind drei Positionen.")
    assert "Menge von" not in text


def test_die_neue_menge_kommt_im_lauf_beim_modell_an_und_der_alte_betrag_ist_ersetzt():
    frage = "Wir bieten sechs Positionen zu je 85 Euro netto an, dazu 19 Prozent Umsatzsteuer. Wie hoch ist der Betrag brutto?"
    verlauf = _verlauf(frage, "(6 * 85 + 6 * 85) * (1 + 19/100)")
    chat = skript({"aktion": "antwort", "text": "Es sind jetzt acht Positionen, der Gesamtbetrag brutto beträgt 606,90 Euro."},
                  {"aktion": "antwort", "text": "Es sind jetzt acht Positionen, der Gesamtbetrag brutto beträgt {gesamt_brutto} Euro."})
    r = K.loese(chat, "Korrektur: es sind acht Positionen.", HEUTE, verlauf=verlauf)
    assert "809,20 Euro" in r["text"] and "606,90" not in r["text"], r
    assert any("809,20" in m for m in chat.gesehen[0])


def test_eine_pause_mit_hat_und_gedauert_ersetzt_die_frueher_genannte_pause():
    frage = "Ich habe heute von 08:40 bis 17:10 gearbeitet, davon 25 Minuten Pause. Wie viele Minuten Arbeitszeit sind das?"
    assert "= 485 Minuten" in U.arbeitstag(frage)[0]
    assert "= 460 Minuten" in U.arbeitstag(frage + "\nKorrektur: die Pause hat 50 Minuten gedauert.")[0]
    assert "= 470 Minuten" in U.arbeitstag(frage + "\nKorrektur: die Pause beträgt 40 Minuten.")[0]


def test_bei_einem_berechneten_arbeitstag_bietet_der_lauf_kein_kalenderwerkzeug_an():
    """Das Modell rief datum("09:10 bis 17:55") auf und fand keine Antwort (Messlauf 50491891749, w4a, w4b)."""
    gesehen = []

    def chat(msgs, schema, max_tokens, timeout=None, tools=None):
        gesehen.append(json.dumps(schema))
        return json.dumps({"aktion": "antwort", "args": [], "text": "Die Arbeitszeit ohne Pause beträgt 490 Minuten."})

    K.loese(chat, "Ich habe heute von 09:10 bis 17:55 gearbeitet, davon 35 Minuten Pause. Wie viele Minuten Arbeitszeit sind das?", HEUTE)
    erstes = json.loads(gesehen[0])
    assert erstes["properties"]["aktion"]["enum"] == ["antwort"], erstes["properties"]["aktion"]  # nur die Antwort: der Befund des Programms ist die Quelle
