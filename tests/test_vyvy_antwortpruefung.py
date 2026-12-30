"""Der fertige Text gegen das, was das Programm weiß (vyvy_core/antwortpruefung.py). Eigene Beträge, Namen und Sätze; der Kern ist echt, das Modell ein Skript."""

from decimal import Decimal as D

import pytest

from vyvy_core import antwortpruefung as P
from vyvy_core import geschuetzt as G
from vyvy_core import kern as K

HEUTE = "2026-12-23"
FRAGE = "Mach mir ein Angebot: sechs Regale zu je 80 Euro netto, dazu 19 Prozent Umsatzsteuer."


def korrektur(anfrage="Korrektur: es sind nur vier Regale.") -> K.Lauf:
    """Sechs, dann vier Regale: netto 480 und 320, brutto 571,20 und 380,80, Steuer 91,20 und 60,80."""
    lauf = K.Lauf(anfrage, HEUTE, kontext=FRAGE, menschlich=f"{FRAGE}\n{anfrage}")
    lauf.ersetzt = {"gesamt_netto": D("480.00"), "gesamt_brutto": D("571.20")}
    lauf.neu_vom_programm = {"gesamt_netto": D("320.00"), "gesamt_brutto": D("380.80")}
    return lauf


@pytest.mark.parametrize("satz", [
    "Der Gesamtbetrag brutto beträgt 380,80 Euro.", "Netto sind es 320 Euro, die Umsatzsteuer beträgt 60,80 Euro.", "Umsatzsteuer (19 %): 60,80 Euro", "Vier Regale zu je 80 Euro netto.",
    "Vorher waren es 480 Euro netto und 571,20 Euro brutto.", "Das sind 190,40 Euro weniger.", "Netto sparen Sie einen Unterschied von 160 Euro.", "Zuzüglich 19 Prozent Umsatzsteuer ergibt sich ein Gesamtbetrag von 380,80 Euro.",
    "Statt 571,20 Euro zahlen Sie jetzt 380,80 Euro.", "Der frühere Gesamtbetrag von 571,20 Euro gilt nicht mehr, neu sind 380,80 Euro."])
def test_richtige_saetze_bleiben_stehen(satz):
    assert P.summen(satz, {}, korrektur()) == []


@pytest.mark.parametrize("satz,richtig", [
    ("Der Gesamtbetrag brutto beträgt 455,60 Euro.", "380,80"), ("Die Umsatzsteuer beträgt 608,00 Euro.", "60,80"), ("Netto sind es 330 Euro.", "320,00"), ("Der Nettobetrag liegt bei 330,00 Euro.", "320,00"),
    ("Das sind 60,80 Euro weniger.", "190,40"), ("Der ursprüngliche Bruttobetrag von 380,80 Euro wurde angepasst.", "geltende")])
def test_was_der_rechnung_widerspricht_wird_beanstandet(satz, richtig):
    funde = P.summen(satz, {}, korrektur())
    assert len(funde) == 1 and richtig in funde[0], funde


def test_im_schreiben_gilt_die_letzte_rechnung_des_gespraechs_und_ein_nachgerechneter_alter_betrag_ist_kein_fehler():
    lauf = K.Lauf("Schreib Frau Tamm eine Mail mit dem Angebot.", HEUTE, kontext=FRAGE, menschlich=FRAGE)
    lauf.rechenlog = [["prozent", ["aufschlag", "320", "19", "gesamtbetrag"], "gesamtbetrag = aufschlag von 320 bei 19 % = 380,80"], ["prozent", ["aufschlag", "480", "19", "alt"], "alt = aufschlag von 480 bei 19 % = 571,20"]]
    brief = "Sehr geehrte Frau Tamm,\n\nder Gesamtbetrag brutto beträgt {} Euro.\n\nMit freundlichen Grüßen"
    werte = G.ableiten(lauf)
    assert P.summen(brief.format("380,80"), werte, lauf) == [] and P.summen(brief.format("571,20"), werte, lauf) == []
    assert "380,80" in P.summen(brief.format("400,00"), werte, lauf)[0]
    assert P.summen("Der Gesamtbetrag brutto beträgt 400,00 Euro.", werte, lauf) == []  # kein Schreiben und keine Korrektur: mehrere Rechnungen können gelten


@pytest.mark.parametrize("satz,erfunden", [
    ("vielen Dank für Ihr Interesse und die Zeit für das Gespräch.", True), ("wie telefonisch besprochen, senden wir Ihnen nach unserem Telefonat die Unterlagen.", True), ("nach unserem Besuch bei Ihnen melden wir uns.", True),
    ("für ein Gespräch stehen wir jederzeit gern zur Verfügung.", False), ("vielen Dank für Ihre Bewerbung.", False), ("wir möchten gern ein Gespräch vereinbaren.", False)])
def test_ein_brief_beruft_sich_auf_kein_erfundenes_gespraech(satz, erfunden):
    brief = f"Sehr geehrter Herr Sand,\n\n{satz}\n\nMit freundlichen Grüßen"
    assert bool(P.erfundener_kontakt(brief, K.Lauf("Schreib Herrn Sand eine Absage für die Stelle im Lager.", HEUTE))) is erfunden
    assert not P.erfundener_kontakt(brief, K.Lauf("Schreib Herrn Sand eine Absage. Wir hatten am Montag telefoniert, das Gespräch und der Besuch waren nett.", HEUTE))


@pytest.mark.parametrize("formel,gut", [
    ('=SUMMEWENN(A:A;"Koch";B:B)', True), ('=SUMMEWENNS(B:B;A:A;"Koch")', True), ('=SUMMEWENNS(C2:C90;A2:A90;"Koch";B2:B90;">100")', True), ('=ZÄHLENWENN(A2:A90;D1)', True), ("=SVERWEIS(D1;A:B;2;FALSCH)", True),
    ("=SUMMEWENN(Tabelle1!A:A;D1;Tabelle1!B:B)", True), ("Die Funktion SUMMEWENN() hilft hier.", True), ('=SUMMEWENNS(A:A;"Koch";B:B)', False), ('=SUMMEWENN("Koch";A:A;B:B)', False), ("=SVERWEIS(A:B;D1;2;FALSCH)", False),
    ('=ZÄHLENWENN("Koch";A:A)', False)])
def test_formeln_mit_falscher_reihenfolge_werden_erkannt(formel, gut):
    assert (P.formeln(f"Nehmen Sie {formel} dafür.") == []) is gut, P.formeln(formel)


def test_unter_dem_brief_steht_nicht_der_name_dessen_um_den_es_geht():
    brief = "Hallo Team,\n\nHerr Lohse fällt aus.\n\nMit freundlichen Grüßen\nJan Lohse"
    assert P.unterschrift(brief, "Schreib ans Team, dass Herr Lohse ausfällt.").endswith("Grüßen\n[Ihr Name]")
    assert P.unterschrift(brief, "Schreib ans Team, dass er ausfällt.", "Ich bin krank. Viele Grüße, Jan Lohse").endswith("[Ihr Name]")
    assert P.unterschrift(brief, "Ich bin Jan Lohse. Schreib ans Team, dass ich ausfalle.") == brief
    assert P.unterschrift(brief.replace("Jan Lohse", "Petra Kern"), "Schreib ans Team, dass Herr Lohse ausfällt. Petra Kern").endswith("Petra Kern")
    assert P.unterschrift("Kein Brief über Herrn Lohse.", "Wer ist Herr Lohse?") == "Kein Brief über Herrn Lohse."


def test_der_kern_verlangt_einen_neuen_versuch_und_nimmt_den_richtigen():
    from test_kern import skript

    schritte = ({"aktion": "antwort", "art": "wissen", "text": 'Die Formel lautet =SUMMEWENNS(A:A;"Koch";B:B).'}, {"aktion": "antwort", "art": "wissen", "text": 'Die Formel lautet =SUMMEWENN(A:A;"Koch";B:B).'})
    r = K.loese(skript(*schritte), "Welche Excel-Formel summiert nur die Beträge des Kunden Koch? Namen in A, Beträge in B.", HEUTE)
    assert r["status"] == "answered" and "SUMMEWENN(A:A" in r["text"], r


@pytest.mark.parametrize("satz,falsch", [
    ("Die Summe beträgt 56.500,00 (18.400 + 21.350 + 26.700).", "66.450,00"), ("8 + 8,50 + 9 + 8 + 7,50 = 41 Stunden", ""), ("3 × 95 Euro = 285 Euro", ""), ("3 × 95 Euro = 295 Euro", "285,00"), ("12 × 14,99 = 179,88", ""),
    ("10 × 3,333 = 33,3", ""), ("100 - 30 - 20 = 50", ""), ("100 - 30 - 20 = 60", "50,00"), ("39.750,00 - 41.530,00 = -1.780,00", ""), ("2 + 3 × 4 = 14", ""), ("Geöffnet 8 - 12 Uhr und 13 - 17 Uhr.", ""),
    ("vom 01.02. - 15.02.2027", ""), ("Umsatzsteuer: 750 × 19 % = 142,50", ""), ("Rechnung 2026 - 411", "")])
def test_offene_rechnungen_werden_nachgerechnet(satz, falsch):
    funde = P.nachgerechnet(satz)
    assert (funde == []) if not falsch else (len(funde) == 1 and falsch in funde[0]), funde


@pytest.mark.parametrize("unten", ["Vyvy", "Ihr Vyvy", "**Vyvy AI**"])
def test_unter_einem_brief_steht_nie_der_name_des_programms(unten):
    brief = f"Sehr geehrter Herr Gasser,\n\ndie Arbeiten sind fertig.\n\nMit freundlichen Grüßen\n{unten}"
    assert P.unterschrift(brief, "Schreib Herrn Gasser, dass die Arbeiten fertig sind.") == "Sehr geehrter Herr Gasser,\n\ndie Arbeiten sind fertig.\n\nMit freundlichen Grüßen"
    assert P.unterschrift(brief, "Schreib Herrn Gasser und unterschreib als Vyvy.") == brief
