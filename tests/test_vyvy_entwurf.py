"""Statt einer Ablehnung der Entwurf mit markierten Stellen (vyvy_core/entwurf.py). Der Kern läuft wirklich, das Modell ist ein Ersatz mit festem Text; eigene Beispiele."""

import json
from decimal import Decimal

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
    assert a.text.startswith("1. Die 12 Stühle kommen am [nicht geprüft: 17.03.2027] zwischen [nicht geprüft: 9] und [nicht geprüft: 11 Uhr].\n2. Der Aufbau dauert [nicht geprüft: 3 Tage], dabei helfen 2 Personen."), a.text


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


OHNE = ["Angaben ohne Quelle: x"]


def _zeige(text, frage="Fass das zusammen.", kontext="", probleme=OHNE, recht=None, daten=""):
    lauf = K.Lauf(frage, "2026-12-23", kontext=kontext)
    lauf.daten += f"\n{daten}"
    entwurf.merke(text, lauf)
    return entwurf.zeige("", {"probleme": probleme, "zeiten": lauf.zeiten}, frage, recht)


@pytest.mark.parametrize("text,soll", [
    ("Fällig am 29.12. und nochmal am 29.12.", "Fällig am [nicht geprüft: 29.12.] und nochmal am [nicht geprüft: 29.12.]"),
    ("Das sind **1.250,50 €** je Monat, CHF 1'250.50 im Jahr.", "Das sind **[nicht geprüft: 1.250,50 €]** je Monat, [nicht geprüft: CHF 1'250.50] im Jahr."),
    ("Am 7. Jänner 2027 um 14:30 Uhr", "Am [nicht geprüft: 7. Jänner 2027] um [nicht geprüft: 14:30 Uhr]"), ("Vom 17.–19.03.2027 oder am 7.1.", "Vom [nicht geprüft: 17.–19.03.2027] oder am [nicht geprüft: 7.1.]"),
    ("Schon [nicht geprüft: 48 Stück] und 48 Stück", "Schon [nicht geprüft: 48 Stück] und [nicht geprüft: 48 Stück]"), ("Tel. 0561 555 0142, Nr. RE-2026/118, 1384.20 Euro", "Tel. [nicht geprüft: 0561 555 0142], Nr. [nicht geprüft: RE-2026/118], [nicht geprüft: 1384.20 Euro]"),
    ("| Stühle | 12 | 1.200 |\n| Tische | 4 | 800 |", "| Stühle | [nicht geprüft: 12] | [nicht geprüft: 1.200] |\n| Tische | [nicht geprüft: 4] | [nicht geprüft: 800] |"), ("Der Versand kostet 9,- im Jahr 2027 und 1 250,00 Euro 2031.", "Der Versand kostet [nicht geprüft: 9,-] im Jahr 2027 und [nicht geprüft: 1 250,00 Euro] [nicht geprüft: 2031].")])
def test_jede_stelle_mit_einer_ziffer_wird_markiert(text, soll):
    gezeigt, art = _zeige(text)
    assert art == "gezeigt" and gezeigt == f"{soll}\n\n{entwurf.SCHLUSS}"


def test_was_in_einer_quelle_steht_oder_gerechnet_ist_bleibt_ohne_klammer():
    lauf = K.Lauf("Fass zusammen: 12 Stühle, zwei Personen, 14.30 Uhr, 200 Euro, 15.01.2027, RE-7/1", "2026-12-23")
    lauf.rechnungen["r1"] = Decimal("238.004")
    entwurf.merke("1. Zum 15. Jänner 2027 um 14:30 Uhr: 12 Stühle, 2 Personen, 200,00 Euro, brutto 238,00 Euro (RE-7/1), Zelle B4.\n2) neu: 77 Tische", lauf)
    text = lauf.zeiten["entwurf"]["text"]
    assert [text[a:b] for a, b, _ in lauf.zeiten["entwurf"]["stellen"]] == ["77"]


@pytest.mark.parametrize("frage,text,probleme,recht", [
    ("Fass das zusammen.", "Es sind viele.", OHNE, None), ("Fass das zusammen.", "Angebot A ist günstiger.", ["Das ist eine Rechnung mit Zahlen der Anfrage: nutze prozent oder rechne, nicht dein Wissen"], None),
    ("Fass das zusammen.", "Es sind 48 Stück.", [*OHNE, "Bedeutung: Freitag passt nicht zum 13.01.2027 (das ist ein Mittwoch)"], None), ("Fass das zusammen.", "Es sind {=6*8} oder 48 Stück.", OHNE, None),
    ("Wie lange ist die gesetzliche Kündigungsfrist in Deutschland?", "Sie beträgt 48 Tage.", OHNE, None), ("Wie lange ist die Probezeit für Arbeitnehmer in Zürich?", "Sie dauert 6 Monate.", OHNE, [{"id": "x"}]),
    ("Fass das zusammen.", " ".join(f"{n}" for n in range(20, 40)), OHNE, None), ("Fass das zusammen.", "Bitte auf AT61 1904 3002 3457 3201 zahlen, 48 Stück.", OHNE, None), ("Fass das zusammen.", "Das kostet neunzig Euro für 48 Stück.", OHNE, None),
    ("Fass das zusammen.", "Es sind 48 Stück bis zum achtzehnten März.", OHNE, None), ("Wie geht das in Excel?", "=WENN(B2>500;B2*0,9;B2) spart 48 Euro", OHNE, None)])
def test_sonst_bleibt_es_bei_der_auskunft_des_kerns(frage, text, probleme, recht):
    assert _zeige(text, frage, probleme=probleme, recht=recht) is None


BETRAG = "die 12 Stühle kosten 1.384,20 Euro."


@pytest.mark.parametrize("frage,text", [
    ("Mail an Frau Lohr: 12 Stühle sind fertig", BETRAG), ("kannst du frau lohr eine zahlungserinnerung machen", BETRAG), ("Mach ein Angebot für 12 Stühle", BETRAG), ("Brief an Frau Lohr wegen der 12 Stühle", BETRAG), ("12 stühle, frau lohr bescheid geben", BETRAG),
    ("Was kosten die 12 Stühle?", f"Frau Lohr,\n{BETRAG}\nLG"), ("Was kosten die 12 Stühle?", f"Werte Frau Lohr,\n{BETRAG}\nHochachtungsvoll"), ("Schreib Frau Lohr wegen der 12 Stühle", "Der Preis beträgt 1384 zuzüglich Versand"),
    ("Schreib Frau Lohr wegen der 12 Stühle", "Preise in Euro:\n- Stuhl 115\n- Tisch 340,50"), ("Schreib Frau Lohr wegen der 12 Stühle", "Es kostet 1.384,-"), ("Schreib Frau Lohr wegen der 12 Stühle", "Sie kosten 45 je Stück")])
def test_ein_schreiben_mit_ungepruefter_summe_bleibt_angehalten(frage, text):
    assert _zeige(text, frage)[1] == "angehalten"


@pytest.mark.parametrize("frage,text,stelle", [
    ("Schreib Frau Lohr eine Zahlungserinnerung über 200 Euro", "bitte überweisen Sie die 200 Euro bis zum 15.01.2027", "15.01.2027"), ("Schreib Frau Lohr eine Zahlungserinnerung über 200 Euro", "bitte überweisen Sie die 200 Euro innerhalb von 14 Tagen", "14 Tagen"),
    ("Was kosten die 12 Stühle?", BETRAG, "1.384,20 Euro"), ("Wie viel ist das zusammen?", "Zusammen 1.384,20 Euro.", "1.384,20 Euro")])
def test_nur_ein_betrag_in_einem_schreiben_haelt_an(frage, text, stelle):
    gezeigt, art = _zeige(text, frage)
    assert art == "gezeigt" and f"[nicht geprüft: {stelle}]" in gezeigt


@pytest.mark.parametrize("schritt", [["rechne", "preis", "1384.20"], ["rechne", "preis", "1384.20*1"], ["prozent", "aufschlag", "1384.20", "19"]])
def test_der_rechner_macht_aus_einer_markierten_zahl_keine_gepruefte(schritt):
    offen = []
    d = NichtVerbundeneDaten()
    a = Assistant(Scripted(lambda msgs, schema=None, **k: json.dumps({"args": [], "art": "daten", "text": "", **(offen.pop(0) if len(offen) > 1 else offen[0])})), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    verlauf = []

    def frage(text, *schritte):
        offen[:] = schritte
        return dialog.antworte(a, acc.ANNA, text, LEER, modus="zentral", web=False, verlauf=verlauf, frist=60.0)

    frage("Fass das Angebot zusammen: 12 Stühle.", {"aktion": "antwort", "text": "Die 12 Stühle kosten zusammen 1.384,20 Euro."})
    z = frage("Schreib Frau Lohr das bitte.", {"aktion": schritt[0], "args": schritt[1:]}, {"aktion": "antwort", "text": "Sehr geehrte Frau Lohr,\n\ndie 12 Stühle kosten 1.384,20 Euro.\n\nMit freundlichen Grüßen\n[Name]"})
    assert z.status == "partial" and "1.384,20" not in z.text, z.text


@pytest.mark.parametrize("anweisung", ["Schreib das als Brief an Frau Lohr.", "Mach das freundlicher.", "Kürze das auf einen Satz."])
def test_eine_zurueckkopierte_klammer_belegt_nichts(anweisung):
    gesehen = []
    d = NichtVerbundeneDaten()
    a = Assistant(Scripted(lambda msgs, schema=None, **k: gesehen.append(str(msgs)) or "x"), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    dialog.antworte(a, acc.ANNA, anweisung, LEER, modus="zentral", web=False, verlauf=[], frist=60.0, auswahl="Die 12 Stühle kosten [nicht geprüft: 1.384,20 Euro] und kommen im März.")
    assert gesehen and "1.384,20" not in "".join(gesehen)


def test_ein_erfundenes_gespraech_steht_markiert_da():
    frage, _ = _gespraech("Sehr geehrte Frau Lohr,\n\nvielen Dank für das Vorstellungsgespräch. Leider haben wir uns anders entschieden.\n\nMit freundlichen Grüßen\n[Name]")
    a = frage("Schreib Frau Lohr eine Absage auf ihre Bewerbung.")
    assert "das [steht nicht im Auftrag: Vorstellungsgespräch]." in a.text and entwurf.SCHLUSS_UMSTAND in a.text and entwurf.SCHLUSS not in a.text


def test_ein_gekuerzter_verlauf_macht_aus_der_markierung_keine_quelle():
    lauf = K.Lauf("Schreib ihr das.", "2026-12-23", kontext="Es kostet [nicht geprüft: 1.384,20 Euro")
    assert V.angaben_ohne_quelle("Es kostet 1.384,20 Euro.", lauf) == ["Angaben ohne Quelle: 1.384,20"] and not V.angaben_ohne_quelle("Es kostet [nicht geprüft: 1.384,20 Euro].", lauf)
