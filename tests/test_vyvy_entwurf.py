"""Statt einer Ablehnung der Entwurf mit markierten Stellen (vyvy_core/entwurf.py). Der Kern läuft wirklich, das Modell ist ein Ersatz mit festem Text; eigene Beispiele."""

import json
from decimal import Decimal

from types import SimpleNamespace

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
    erste = frage("Fass das zusammen: 12 Stühle.")
    assert "[nicht geprüft: 1.384,20 Euro]" in erste.text
    zweite = frage("Schreib ihr das bitte.")
    assert zweite.trace["entwurf"] == "angehalten" and "1.384,20" not in zweite.text


def test_bestaetigt_die_person_den_betrag_ist_er_belegt():
    brief = "Sehr geehrte Frau Lohr,\n\ndie 12 Stühle kosten 1.384,20 Euro.\n\nMit freundlichen Grüßen\n[Name]"
    frage, _ = _gespraech("Die 12 Stühle kosten zusammen 1.384,20 Euro.", brief)
    frage("Fass das zusammen: 12 Stühle.")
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
    lauf.rechenlog.append(["rechne", ["r1", "200*1.19"], "r1 = 200*1.19 = 238"])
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


BRIEF = "Sehr geehrte Frau Lohr,\n\n{}\n\nMit freundlichen Grüßen\n[Name]"


@pytest.mark.parametrize("frage,satz", [
    ("Schreib Frau Lohr eine Zahlungserinnerung.", "bitte überweisen Sie 1.384,20 Euro."), ("Schreib Frau Lohr eine freundliche Mahnung.", "wir berechnen 40 Euro Mahngebühr."), ("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "die Stühle kosten zusammen 1.200 Euro."),
    ("Schreib Frau Lohr eine Mahnung über 85 Euro.", "bitte zahlen Sie 85 Euro und 170 Euro Schadenersatz."), ("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "der Preis beträgt 5 Euro je Stuhl."), ("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "sie kosten eintausenddreihundert Euro."),
    ("Schreib Frau Lohr eine Mahnung zur Rechnung 118 vom 15.11.2026.", "offen ist der Betrag von 118 Euro."), ("Schreib Frau Lohr eine Mahnung zur Rechnung 118 vom 15.11.2026.", "die Mahngebühr beträgt 15 Euro."), ("Schreib Frau Lohr, die Lieferung geht an den Ring 25 um 14:30 Uhr.", "die Anfahrt kostet 25 Euro."),
    ("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "sie kosten 12 Euro je Stuhl."), ("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "das kostet neunzig €."), ("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "der Preis ist 9 pro Stuhl."),
    ("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "das macht zwölf fünfzig."), ("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "das sind 2 Mio. Euro.")])
@pytest.mark.parametrize("art", ["wissen", "daten"])
def test_ein_erfundener_betrag_in_einem_brief_kommt_nie_durch(frage, satz, art):
    """Auch wenn die Frage keine Zahl nennt und das Modell seine Antwort „Wissen“ nennt: Der Kern prüfte dann nichts."""
    a = _gespraech(BRIEF.format(satz), art=art)[0](frage)
    assert a.status == "partial" and a.trace.get("entwurf") != "gezeigt" and satz not in a.text, a.text


@pytest.mark.parametrize("frage,satz", [
    ("Schreib Frau Lohr eine Zahlungserinnerung über 1250.", "bitte überweisen Sie 1.250,00 Euro."), ("Schreib Frau Lohr: 3 Stunden Beratung zu 180 Franken.", "für 3 Stunden Beratung berechnen wir 540 Franken."), ("Schreib Frau Lohr eine Mahnung über 85 Euro plus 5 Euro Gebühr.", "zusammen sind das 90 Euro."),
    ("Schreib Frau Lohr: 500 Euro netto plus 19 Prozent Umsatzsteuer.", "der Gesamtbetrag ist 595,00 Euro, davon 95 Euro Umsatzsteuer."), ("Schreib Frau Lohr, dass zweihundert Euro offen sind.", "es sind noch 200 Euro offen."), ("Schreib Frau Lohr, sie soll 200 Euro in Halle 14 zahlen, Auftrag 4711.", "bitte zahlen Sie die 200 Euro in Halle 14, Auftrag 4711."),
    ("Schreib Frau Lohr eine Zahlungserinnerung.", "bitte überweisen Sie [Betrag].")])
def test_ein_belegter_betrag_in_einem_brief_geht_durch(frage, satz):
    lauf = K.Lauf(frage, "2026-12-23")
    assert entwurf.ungepruefter_betrag(BRIEF.format(satz), lauf) == []


def test_eine_erfundene_frist_im_brief_steht_in_klammern_auch_wenn_der_kern_sie_durchliess():
    a = _gespraech(BRIEF.format("bitte antworten Sie innerhalb von 14 Tagen, in Halle 7, 1010 Wien."), art="wissen")[0]("Schreib Frau Lohr, sie soll sich melden.")
    assert a.status == "partial" and "innerhalb von [nicht geprüft: 14 Tagen], in Halle 7, [nicht geprüft: 1010] Wien." in a.text and entwurf.SCHLUSS in a.text


def test_das_datumswerkzeug_belegt_keinen_erfundenen_tag():
    offen = [{"aktion": "datum", "args": ["17.03.2027"]}, {"aktion": "antwort", "art": "daten", "text": BRIEF.format("die Lieferung ist am 17.03.2027.")}]
    d = NichtVerbundeneDaten()
    a = Assistant(Scripted(lambda msgs, schema=None, **k: json.dumps({"args": [], "text": "", **(offen.pop(0) if len(offen) > 1 else offen[0])})), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    z = dialog.antworte(a, acc.ANNA, "Schreib Frau Lohr, dass die Lieferung kommt.", LEER, modus="zentral", web=False, verlauf=[], frist=60.0)
    assert "am [nicht geprüft: 17.03.2027]." in z.text, z.text


@pytest.mark.parametrize("frage", ["Welchen Satz kann ich Frau Lohr dazu schicken?", "Und als Text für WhatsApp?", "Zeig mir ein Angebot für Frau Lohr über 12 Stühle", "Kannst du mir den Text für das Angebot geben?"])
def test_ein_text_zum_weitergeben_ist_keine_auskunft(frage):
    assert _zeige(BETRAG, frage)[1] == "angehalten"


def test_zahlwoerter():
    assert [entwurf._wortzahl(w) for w in ("zweihundert", "eintausenddreihundert", "fünfundvierzig", "tausendzweihundertfünfzig", "hundert", "zwölf", "Hundert", "Verstand", "Wochenende", "tausendmal")] == [200, 1300, 45, 1250, 100, 12, 100, None, None, None]


# ---- dritte Durchsicht, 23.12.2026
LISTE = "[Blatt1]\n| Zeile | A | B | C | D |\n| 1 | Kunde | Rechnung | Menge | Offen |\n| 2 | Beck | R-101 | 12 | 1260 |\n| 3 | Auer | R-102 | 40 | 1300 |\n| 4 | Lohr | R-103 | 7 | 480 |"


def _mit_liste(frage, satz, liste=LISTE):
    lauf = K.Lauf(frage, "2026-12-23")
    lauf.daten += f"\n{liste}"
    return entwurf.ungepruefter_betrag(BRIEF.format(satz), lauf)


@pytest.mark.parametrize("satz", ["offen sind 480,00 Euro und 40 Euro Mahngebühr.", "offen sind 20 Euro.", "offen sind 3 Euro Porto.", "offen sind 7 Euro.", "offen sind 820 Euro.", "offen sind 1.260 Euro."])
def test_eine_liste_belegt_nur_ihre_betraege_und_nur_die_der_eigenen_zeile(satz):
    assert _mit_liste("Schreib Frau Lohr eine Mahnung.", satz)


def test_der_betrag_aus_der_eigenen_zeile_geht_durch():
    assert _mit_liste("Schreib Frau Lohr eine Mahnung.", "offen sind 480,00 Euro aus der Rechnung R-103.") == []
    assert _mit_liste("Schreib dem mit dem höchsten Betrag eine Mahnung.", "die Rechnung R-102 über 1.300,00 Euro ist offen.") == []


@pytest.mark.parametrize("schritte", [[["rechne", ["preis", "12*100"]]], [["rechne", ["preis", "12*2"]]], [["rechne", ["preis", "12*60"]]]])
def test_eine_stueckzahl_wird_auch_ueber_den_rechner_nie_zum_preis(schritte):
    lauf = K.Lauf("Schreib Frau Lohr, dass die 12 Stühle fertig sind.", "2026-12-23")
    for name, args in schritte:
        try:
            K.fuehre_aus(name, args, lauf)
        except ValueError:
            return
    wert = K.T.de_number(lauf.rechnungen["preis"])
    assert entwurf.ungepruefter_betrag(BRIEF.format(f"die Stühle kosten {wert} Euro."), lauf)


def test_eine_eigene_schaetzung_des_modells_belegt_den_naechsten_brief_nicht():
    frage, verlauf = _gespraech("Ein Bürostuhl kostet etwa 250 Euro.", BRIEF.format("ein Bürostuhl kostet 250 Euro."), art="wissen")
    frage("Wie viel kostet ein Bürostuhl?")
    a = frage("Schreib Frau Lohr ein Angebot dafür.")
    assert "250 Euro" not in a.text and a.status == "partial", a.text


@pytest.mark.parametrize("frage", ["Mahnung Frau Lohr", "mahnung lohr", "SMS Frau Lohr, Stühle fertig", "Kannst du Frau Lohr mahnen?", "Zahlungsaufforderung Frau Lohr", "Bitte Frau Lohr höflich um Zahlung"])
def test_auch_ein_knapper_auftrag_ist_ein_schreiben(frage):
    assert entwurf.ungepruefter_betrag("Wir bitten um Überweisung von 1.384,20 Euro.", K.Lauf(frage, "2026-12-23"))


@pytest.mark.parametrize("frage,satz", [
    ("Schreib Frau Lohr zur Rechnungsnummer 4711.", "bitte überweisen Sie 4.711 Euro."), ("Schreib Frau Lohr zur Bestellnummer 480.", "bitte zahlen Sie 480 Euro."), ("Schreib Frau Lohr, der Verbrauch war 350 kWh.", "das kostet 350 Euro."), ("Schreib Frau Lohr, der Tisch ist 120 x 80 cm.", "er kostet 200 Euro."),
    ("Schreib Frau Lohr, es waren 38,5 Stunden.", "das macht 38,50 Euro."), ("Schreib Frau Lohr nach 1010 wien.", "das macht 1010 Euro."), ("Schreib Frau Lohr, dass die 12 tische da sind.", "das sind 12 Euro je Tisch.")])
def test_eine_zahl_ohne_geldbedeutung_belegt_keinen_betrag(frage, satz):
    assert entwurf.ungepruefter_betrag(BRIEF.format(satz), K.Lauf(frage, "2026-12-23"))


def test_ein_brief_mit_sehr_vielen_erfundenen_terminen_wird_angehalten():
    a = _gespraech(BRIEF.format("Termine: " + ", ".join(f"{t:02d}.03.2027" for t in range(1, 15))), art="wissen")[0]("Schreib Frau Lohr die Termine.")
    assert a.status == "partial" and a.text.startswith(entwurf.ZU_VIELE)


@pytest.mark.parametrize("frage,satz", [
    ("Schreib Frau Lohr, dass wir uns um 10 Uhr treffen.", "wir treffen uns um 10:00 Uhr."), ("Schreib Frau Lohr: Treffen am Dienstag um 10.", "wir treffen uns um 10:00 Uhr."), ("Schreib Frau Lohr, wir sind von 8 bis 12 Uhr da.", "wir sind von 8:00 bis 12:00 Uhr da."), ("Schreib Frau Lohr, dass ich morgen komme.", "ich komme morgen, am 24.12.2026."),
    ("Schreib Frau Lohr, sie soll binnen einer Woche antworten.", "bitte antworten Sie innerhalb von 7 Tagen."), ("Schreib Frau Lohr: Feier am 18.12.2027, Anmeldung bis 1.12.", "bitte melden Sie sich bis 01.12.2027 an."), ("Schreib Frau Lohr eine Frist bis 15.1.", "bitte antworten Sie bis zum 15.01.2027.")])
def test_dieselbe_angabe_anders_geschrieben_bekommt_keine_klammer(frage, satz):
    lauf = K.Lauf(frage, "2026-12-23")
    assert entwurf._pruefe(BRIEF.format(satz), lauf) == ([], "")


def test_ein_datum_aus_einem_erfundenen_tag_gerechnet_ist_auch_erfunden():
    lauf = K.Lauf("Schreib Frau Lohr, dass wir eine Woche später liefern.", "2026-12-23")
    lauf.cache["datum|1 Woche nach dem 17.03.2027"] = K.fuehre_aus("datum", ["1 Woche nach dem 17.03.2027"], lauf)
    assert [x[2] for x in entwurf._pruefe(BRIEF.format("wir liefern am 24.03.2027."), lauf)[0]] == [False]


@pytest.mark.parametrize("satz", ["netto 1.080,00 Euro\nBrutto: 1.296,00 Euro", "netto 1.500,00 Euro\nBrutto: 1.800,00 Euro"])
def test_ein_richtiges_angebot_ueber_tausend_euro_wird_nicht_abgelehnt(satz):
    netto = "1080" if "1.080" in satz else "1500"
    offen = [{"aktion": "prozent", "args": ["aufschlag", netto, "20", "brutto"]}, {"aktion": "antwort", "art": "daten", "text": BRIEF.format(satz)}]
    d = NichtVerbundeneDaten()
    a = Assistant(Scripted(lambda msgs, schema=None, **k: json.dumps({"args": [], "text": "", **(offen.pop(0) if len(offen) > 1 else offen[0])})), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)
    z = dialog.antworte(a, acc.ANNA, f"Schreib Frau Lohr ein Angebot über {netto} Euro netto plus 20 Prozent Umsatzsteuer.", LEER, modus="zentral", web=False, verlauf=[], frist=60.0)
    assert z.status == "answered" and satz in z.text, z.text


# ---- letzte Gegenprobe, 23.12.2026
@pytest.mark.parametrize("frage,satz", [
    ("Schreib Frau Lohr, dass die Miete von 850 auf 890 Euro steigt.", "die Miete steigt von 850 Euro auf 890 Euro."), ("Schreib Frau Lohr, es kostet zwischen 300 und 400 Euro.", "es kostet zwischen 300 Euro und 400 Euro."), ("Schreib Frau Lohr, sie schuldet uns noch 480.", "offen sind noch 480,00 Euro."),
    ("Schreib Frau Lohr: 480 offen seit november", "480 Euro sind seit November offen."), ("Schreib Frau Lohr, sie bekommt 50 zurück", "Sie bekommen 50 Euro zurück."), ("Schreib Frau Lohr: 200 Anzahlung, 640 bei Lieferung", "die Anzahlung ist 200 Euro, bei Lieferung zahlen Sie 640 Euro."),
    ("Schreib Frau Lohr eine Mahnung: 480 Euro + 10 Mahnspesen", "offen sind 480 Euro und 10 Euro Mahnspesen, zusammen 490 Euro."), ("Schreib Frau Lohr, unser Stundensatz 95 gilt weiter", "der Stundensatz ist 95 Euro."), ("Schreib Frau Lohr, höchstens 1.600", "wir zahlen höchstens 1.600 Euro."),
    ("Schreib Frau Lohr: 1200 statt 1350", "der Preis ist 1.200 Euro statt 1.350 Euro."), ("Schreib Frau Lohr: Stuhl 45, Tisch 180, Lampe 60 Euro", "der Stuhl kostet 45 Euro, der Tisch 180 Euro, die Lampe 60 Euro.")])
def test_ein_betrag_der_person_ohne_waehrung_geht_durch(frage, satz):
    assert entwurf.ungepruefter_betrag(BRIEF.format(satz), K.Lauf(frage, "2026-12-23")) == []


def _tab(kopf, *zeilen):
    return "\n".join(["[Blatt1]", "| Zeile | " + " | ".join("ABCDEFG"[:len(kopf)]) + " |", *(f"| {i} | " + " | ".join(z) + " |" for i, z in enumerate((kopf, *zeilen), 1))])


POSTEN = _tab(("Kunde", "Ort", "Rechnung", "Fällig", "Status", "Offen"), ("Beck", "Wien", "R-101", "01.11.2026", "offen", "1260"), ("Auer", "Graz", "R-102", "02.12.2026", "offen", "1300"), ("Cordes", "Linz", "R-103", "09.12.2026", "bezahlt", "0"), ("Summe", "", "", "", "", "2560"))
LAGER = _tab(("Artikel", "Bestand", "Preis"), ("Stuhl", "12", "45"), ("Schrank", "4", "310"), ("Korb", "30", "8"))


@pytest.mark.parametrize("satz", ["offen sind 1.260 Euro, fällig war der 01.11.2026.", "1.260 Euro ist noch offen.", "Wien, 23.12.2026: bitte zahlen Sie 1.260 Euro.", "offener Betrag: 1.260,00", "in Summe sind 2.560 Euro offen."])
@pytest.mark.parametrize("liste", [POSTEN, POSTEN.replace("Cordes", "Lohr")])
def test_der_betrag_eines_anderen_kunden_kommt_nie_durch(satz, liste):
    assert _mit_liste("Schreib Frau Lohr eine Mahnung.", satz, liste)


@pytest.mark.parametrize("frage,satz,liste", [
    ("Schreib Frau Lohr die Preise.", "Stühle kosten je 45 Euro, Schränke 310 Euro, Körbe 8 Euro.", LAGER), ("Schreib Beck eine Mahnung.", "offen sind 1.260,00 Euro.", POSTEN), ("Schreib dem Chef, wie viel insgesamt offen ist.", "insgesamt sind 2.560 Euro offen.", POSTEN),
    ("Schreib Beck eine Mahnung.", "offen sind 1.260 Euro.", POSTEN.replace("| Offen |", "| Forderung |")), ("Schreib Frau Lohr den Betrag.", "die Beratung kostet CHF 1'351.25.", _tab(("Position", "CHF"), ("Beratung", "1'351.25"), ("Reise", "80.00")))])
def test_der_betrag_aus_der_gemeinten_zeile_geht_durch(frage, satz, liste):
    assert _mit_liste(frage, satz, liste) == []


@pytest.mark.parametrize("kopf,wert,satz", [("Kostenstelle", "480", "das sind 480 Euro."), ("USt-Satz %", "20", "20 Euro Mahngebühr."), ("Stunden gesamt", "41", "der Stundenlohn ist 41 Euro.")])
def test_eine_spalte_ohne_geld_belegt_keinen_betrag(kopf, wert, satz):
    assert _mit_liste("Schreib Beck kurz.", satz, _tab(("Kunde", kopf), ("Beck", wert), ("Auer", "7")))


def test_tag_ohne_jahr_meint_den_kommenden():
    lauf = K.Lauf("Schreib Frau Lohr eine Mahnung über 480 Euro, bis 15.1.", "2026-12-23")
    assert entwurf._pruefe(BRIEF.format("bitte zahlen Sie 480 Euro bis zum 15.01.2027."), lauf) == ([], "")
    assert entwurf._pruefe(BRIEF.format("bitte zahlen Sie 480 Euro bis zum 15.01.2026."), lauf)[0]
    war = K.Lauf("Schreib Frau Lohr, die Rechnung war am 1.12. fällig.", "2026-12-23")
    assert entwurf._pruefe(BRIEF.format("die Rechnung war am 01.12.2026 fällig."), war) == ([], "")


@pytest.mark.parametrize("antwort,satz", [("Üblich sind fünf Prozent oder 40 Euro.", "die Mahngebühr beträgt 40 Euro."), ("Das kostet zwischen hundert und 250 Euro.", "das kostet 250 Euro."), ("Das kostet hundert Euro.", "das kostet 100 Euro.")])
def test_auch_neben_einem_betrag_in_worten_wird_die_schaetzung_gemerkt(antwort, satz):
    frage, verlauf = _gespraech(antwort, BRIEF.format(satz), art="wissen")
    frage("Was ist als Mahngebühr üblich?")
    assert satz not in frage("Schreib Frau Lohr eine Mahnung.").text


def test_ein_gesetzestext_ist_keine_geldquelle():
    lauf = K.Lauf("Schreib Frau Lohr eine Mahnung, sie ist im Verzug.", "2026-12-23")
    lauf.daten += "\nGeprüfte Rechtsquelle (§ 288 BGB): Pauschale 40 Euro, nicht bei Verbrauchern."
    assert entwurf.ungepruefter_betrag(BRIEF.format("dazu kommt eine Pauschale von 40 Euro."), lauf)


def test_menge_mal_gesamtpreis_ist_kein_betrag():
    assert entwurf.ungepruefter_betrag(BRIEF.format("zusammen 5.760 Euro."), K.Lauf("Schreib Frau Lohr: 12 Stühle für zusammen 480 Euro.", "2026-12-23"))


def test_ein_erfundener_monat_steht_in_klammern():
    assert "[nicht geprüft: März 2027]" in _zeige("Die 48 Stühle kommen im März 2027.")[0] and "März 2027 " in _zeige("Die 48 Stühle kommen im März 2027 an.", "Fass zusammen: Lieferung im März.")[0]


def test_in_einer_mahnung_mit_vergangenem_rechnungstag_ist_die_frist_trotzdem_kuenftig():
    lauf = K.Lauf("Schreib Frau Lohr: die Rechnung vom 15.11. ist offen, bitte bis 10.1. zahlen", "2026-12-23")
    assert entwurf._pruefe(BRIEF.format("die Rechnung vom 15.11.2026 ist offen, bitte zahlen Sie bis zum 10.01.2027."), lauf) == ([], "")
    assert entwurf._pruefe(BRIEF.format("bitte zahlen Sie bis zum 10.01.2026."), lauf)[0]


@pytest.mark.parametrize("frage,satz", [("Schreib Frau Lohr: Treffen um 14 am Montag", "das kostet 14 Euro."), ("Schreib Frau Lohr, der Kilometerstand ist 48200", "das kostet 48.200 Euro."), ("Schreib Frau Lohr zum Konto 4711", "das kostet 4.711 Euro."), ("Schreib Frau Lohr, sie ist seit 2019 Kundin", "das kostet 2.019 Euro.")])
def test_weitere_zahlen_ohne_geldbedeutung(frage, satz):
    assert entwurf.ungepruefter_betrag(BRIEF.format(satz), K.Lauf(frage, "2026-12-23"))


def test_das_total_einer_rechnung_und_die_summe_zweier_eigener_zeilen_gehen_durch():
    assert _mit_liste("Schreib Frau Lohr den Rechnungsbetrag.", "der Betrag ist CHF 1'351.25.", _tab(("Position", "CHF"), ("Beratung", "1'000.00"), ("Reise", "250.00"), ("MWST", "101.25"), ("Total", "1'351.25"))) == []
    zwei = _tab(("Kunde", "Rechnung", "Offen"), ("Auer", "R-1", "1300"), ("Beck", "R-2", "80"), ("Auer", "R-3", "240"), ("Cordes", "R-4", "99"), ("Dorn", "R-5", "12"), ("Ebner", "R-6", "44"), ("Summe", "", "1775"))
    assert _mit_liste("Schreib Auer eine Mahnung.", "offen sind 1.300 Euro und 240 Euro, zusammen 1.540 Euro.", zwei) == []
    assert _mit_liste("Schreib Auer eine Mahnung.", "offen sind 1.775 Euro.", zwei)


def test_ein_roher_werkzeugaufruf_ist_kein_entwurf():
    assert _zeige("Es sind 48 Stück.\n<tool_call>\n<function=zeit>\n</function>\n</tool_call>") is None


def test_eine_rechtsauskunft_wird_nicht_als_entwurf_gezeigt_auch_wenn_die_frage_von_einer_mahnung_spricht():
    assert _zeige("Sie verjährt am 31.12.2026.", "wir haben noch ne rechnung offen, wann verjährt die, und reicht es wenn wir heut ne mahnung schicken?", recht=[{"id": "de-verjaehrung"}]) is None


FUND = "Dazu habe ich keine geprüfte Antwort. Gefunden habe ich:\n- Rechnungsnummer: 4817\nGesamtbetrag 1.309,00 Euro"


def _zeige_mit_fund(roh: str, *falsch: str, frage: str = "Lies die Datei beleg-1.pdf und nenne mir Nummer und Betrag.", fund: str = FUND):
    stellen = [(roh.index(f), roh.index(f) + len(f), "Euro" in f) for f in falsch]
    return entwurf.zeige(fund, {"probleme": ["Angaben ohne Quelle: 1.190,00 Euro"], "zeiten": {"entwurf": {"text": roh, "stellen": stellen}}}, frage)


def test_ist_in_einer_auskunft_keine_zahl_belegt_steht_da_was_das_programm_gefunden_hat():
    """Seit dem Nachmittag des 23.12.2026 kam hier die erfundene Nummer mit Klammer; aufgefallen am Lasttest, den die Cloud ohne Texterkennung übersprang."""
    assert _zeige_mit_fund("Rechnungsnummer 4807, Gesamtbetrag 1.190,00 Euro.", "4807", "1.190,00 Euro") is None
    assert _zeige_mit_fund("beleg-1.pdf: Rechnungsnummer 4807.", "4807") is None
    teils = _zeige_mit_fund("Rechnungsnummer 4817, Gesamtbetrag 1.190,00 Euro.", "1.190,00 Euro")
    assert teils is not None and "Rechnungsnummer 4817, Gesamtbetrag [nicht geprüft: 1.190,00 Euro]" in teils[0]
    ohne_fund = _zeige_mit_fund("Rechnungsnummer 4807.", "4807", fund="Dazu habe ich keine geprüfte Antwort.")
    assert ohne_fund is not None and "[nicht geprüft: 4807]" in ohne_fund[0]


@pytest.mark.parametrize("frage, text, markiert", [
    ("Erinnere die Muster GmbH an die offene Rechnung.", "Sehr geehrte Damen und Herren,\n\nbitte überweisen Sie den Betrag bis zum nächsten Werktag.", "bis zum nächsten Werktag"),
    ("Schreib Herrn Beck, dass das Angebot kommt.", "Sehr geehrter Herr Beck,\n\ndas Angebot erhalten Sie bis Ende der Woche.", "bis Ende der Woche"),
    ("Schreib Herrn Beck, dass er sich bis Freitag melden soll.", "Sehr geehrter Herr Beck,\n\nbitte melden Sie sich bis zum kommenden Freitag.", ""),
    ("Schreib Frau Abel, dass wir es morgen gutschreiben.", "Sehr geehrte Frau Abel,\n\nwir schreiben den Betrag bis morgen gut.", ""),
    ("Schreib Herrn Beck, dass wir uns melden.", "Sehr geehrter Herr Beck,\n\nwir melden uns so bald wie möglich.", ""),
])
def test_eine_erfundene_frist_in_worten_wird_markiert(frage, text, markiert):
    """Lauf 51491830897, k13: Die Mahnung verlangte Zahlung „bis zum nächsten Werktag“, verlangt hatte das niemand."""
    lauf = SimpleNamespace(anfrage=frage, kontext="", menschlich=frage, daten="", heute="2026-12-24", rechnungen={}, rechenlog=[], cache={}, prozente=[], genutzt=set(), zeiten={})
    stellen, _ = entwurf._pruefe(text, lauf)
    assert [text[a:b] for a, b, _ in stellen] == ([markiert] if markiert else [])


@pytest.mark.parametrize("frage,text,offen", [
    ("zusage, 1. bis 5. märz 2027, halbtags von 8 bis 12", "Vom 01.03. bis 05.03.2027, von 08:00 bis 12:00 Uhr.", []),
    ("8. bis 12.2. ist ok", "Vom 8.2. bis 12.2. passt es.", []),
    ("der 5.1. geht, aber erst ab 9. ins lager nur mit begleitung", "Am 5.1. erst ab 09:00 Uhr.", []),
    ("die tür kommt erst am 18. januar statt am 11.", "Sie kommt am 18. Januar statt am 11. Januar.", []),
    ("der preis soll bis ende 2027 fest bleiben", "Guten Tag,\nfest bis zum Ende des Jahres 2027.\nMit freundlichen Grüßen", []),
    # Gegenproben: Was die Frage nicht nennt, bleibt markiert
    ("zusage, 1. bis 5. märz 2027, halbtags von 8 bis 12", "Am 03.04.2027 um 07:00 Uhr.", ["03.04.2027", "07:00 Uhr"]),
    ("erst ab 5 personen und von 2 bis 3 tage", "Ab 05:00 Uhr, von 02:00 Uhr an.", ["05:00 Uhr", "02:00 Uhr"]),
    ("der preis soll bis ende 2027 fest bleiben", "Guten Tag,\nfest bis zum Ende des Jahres 2026.\nMit freundlichen Grüßen", ["bis zum Ende des Jahres"]),
    ("die tür kommt erst am 18. januar statt am 11.", "Sie kommt am 11. Februar.", ["11. Februar"]),
    ("betrieb zu vom 28.12. bis 31.12.2026", "Zu vom 28.12. bis zum 31.12.2026.", []),
    ("rechnung vom 1.3.2027, fällig am 31.3.2027", "Urlaub vom 01.03. bis 31.03.2027.", ["01.03. bis 31.03.2027"])])
def test_uebliche_kurzformen_der_frage_sind_eine_quelle(frage, text, offen):
    assert [text[a:b] for a, b, _ in entwurf._pruefe(text, K.Lauf(frage, "2026-12-26"))[0]] == offen



BRIEF = "Sehr geehrte Frau Lohr,\n\n{}\n\nMit freundlichen Grüßen\n[Name]"


@pytest.mark.parametrize("satz", ["Sie befinden sich nach § 286 BGB in Verzug.", "nach §§ 286, 288 Abs. 2 BGB befinden Sie sich in Verzug.", "nach Art. 82 DSGVO und § 286a BGB melden wir uns."])
def test_eine_fundstelle_ist_kein_geldbetrag(satz):
    """„286 BGB“ hielt bis zum 01.01.2027 das ganze Schreiben an, als stünde dort ein erfundener Betrag. Gezeigt wird es jetzt, die Nummer bleibt als ungeprüft markiert."""
    frage, _ = _gespraech(BRIEF.format(satz))
    a = frage("Schreib Frau Lohr eine Zahlungserinnerung.")
    assert a.trace["entwurf"] == "gezeigt" and entwurf.ANGEHALTEN not in a.text and "[nicht geprüft:" in a.text, a.text


@pytest.mark.parametrize("satz", ["nach § 286 BGB schulden Sie uns 1.384,20 Euro.", "nach § 286 BGB zahlen Sie 450 sofort.", "nach § 286 BGB sind 500 € fällig.", "gemäß § 286, 1.250,00 sind offen."])
def test_neben_einer_fundstelle_haelt_ein_erfundener_betrag_das_schreiben_weiter_an(satz):
    frage, _ = _gespraech(BRIEF.format(satz))
    a = frage("Schreib Frau Lohr eine Zahlungserinnerung.")
    assert a.trace["entwurf"] == "angehalten" and a.text.startswith(entwurf.ANGEHALTEN), a.text
