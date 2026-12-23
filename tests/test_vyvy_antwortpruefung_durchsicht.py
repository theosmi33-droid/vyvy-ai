"""Richtige Sätze, die die erste Fassung der Zusatzprüfungen zu Unrecht beanstandet hätte, und falsche, die durchgingen: Funde einer unabhängigen Durchsicht am 23.12.2026. Jeder Fehlalarm kostet einen Modellversuch von
rund 40 Sekunden, der zweite die Antwort."""

import pytest
from test_kern import skript
from test_vyvy_antwortpruefung import HEUTE, korrektur

from vyvy_core import antwortpruefung as P
from vyvy_core import kern as K
from vyvy_core import quellenpflicht as QP
from vyvy_core import unterlagen_pruefung as U

Q = [{"id": "x"}]


@pytest.mark.parametrize("satz", [
    "3 Monate × 49,90 Euro + 29 Euro = 178,70 Euro", "1'200 Franken + 300 Franken = 1'500 Franken", "09:15 + 45 Minuten = 10:00 Uhr", "8 – 12 = 4 Stunden", "-250 Euro + 400 Euro = 150 Euro",
    "Nein, die Rechnung 100 + 200 = 350 stimmt nicht. Richtig sind 300.", "Anzahl der Nächte: 3\n- 3 × 94 Euro = 282 Euro", "4 · 80 + 20 = 340", "1.200 / 12 × 3 = 300", "600 : 4 + 20 = 170", "(100 + 20) × 3 + 5 = 365",
    "1.200 Euro Miete + 180 Euro + 60 Euro = 1.440 Euro", "10 % von 500 Euro + 20 Euro = 70 Euro", "1. März 2027 + 14 Tage = 15. März 2027", "Summe 2026 (18.400 + 21.350 + 26.700): 66.450 Euro", "Rechnung 4711 (320 + 60,80 Euro)",
    "Position 1 – 4 × 80 Euro = 320 Euro", "7,33 Stunden × 45 Euro = 330,00 Euro", "2 Stunden + 30 Minuten = 2,5 Stunden", "3 × 94 = 282 + 24 = 306"])
def test_richtige_rechnungen_bleiben_stehen(satz):
    assert P.nachgerechnet(satz) == []


@pytest.mark.parametrize("satz", ["18.400 + 21.350 + 26.700 = **56.500**", "1'200 + 300 = 1'600", "4 · 80 = 330", "7,8 + 8 = 15", "- 4 × 80 Euro = 340 Euro", "Zusammen: 100 + 20 = 130 Euro", "12 × 14,99 = 180,88"])
def test_falsche_rechnungen_fallen_auf(satz):
    assert len(P.nachgerechnet(satz)) == 1


def test_eine_fremde_falsche_rechnung_im_vorgelegten_text_wird_mit_uebersetzt():
    assert P.nachgerechnet("The total is 100 + 200 = 350 euros.", "Übersetze: Die Summe ist 100 + 200 = 350 Euro.") == []


@pytest.mark.parametrize("satz", [
    "Netto 320 Euro + Umsatzsteuer 60,80 Euro = brutto 380,80 Euro", "Netto: 320 Euro | Umsatzsteuer: 60,80 Euro | Brutto: 380,80 Euro", "Gesamtbetrag inkl. MwSt: 380,80 Euro", "Ohne Umsatzsteuer sind es 320 Euro",
    "Es geht um 380,80 Euro brutto", "Nach der Reduzierung sind 380,80 Euro brutto zu zahlen", "Der ursprüngliche Betrag wird durch 380,80 Euro brutto ersetzt", "Ein Regal kostet 95,20 Euro brutto", "rund 381 Euro brutto",
    "Mit Skonto bleiben nur noch 373,18 Euro brutto", "320 Euro plus Umsatzsteuer", "19 % Umsatzsteuer auf 320 Euro sind 60,80 Euro", "Der Bruttobetrag sinkt von 571,20 Euro auf 380,80 Euro.",
    "Sie müssen keine 571,20 Euro mehr zahlen, sondern 380,80 Euro.", "Bei 30 Prozent Anzahlung sind das 114,24 Euro brutto."])
def test_richtige_betraege_nach_einer_korrektur_bleiben_stehen(satz):
    assert P.summen(satz, {}, korrektur()) == []


@pytest.mark.parametrize("satz,richtig", [("Der Bruttobetrag beträgt jetzt 455,60 Euro.", "380,80"), ("Der Gesamtbetrag beträgt jetzt 400 Euro.", "380,80"), ("**Brutto:** 455,60 Euro", "380,80"),
                                          ("Der Gesamtbetrag ist jetzt 380,80 Euro brutto, die Umsatzsteuer beträgt 91,20 Euro.", "60,80")])
def test_falsche_betraege_nach_einer_korrektur_fallen_auf(satz, richtig):
    funde = P.summen(satz, {}, korrektur())
    assert len(funde) == 1 and richtig in funde[0], funde


@pytest.mark.parametrize("satz", [
    "Der Gesamtbetrag sinkt um 190,40 Euro auf 380,80 Euro.", "Insgesamt sparen Sie 190,40 Euro, neu sind es 380,80 Euro brutto.", "Die Umsatzsteuer sinkt um 30,40 Euro auf 60,80 Euro.", "Wie zuletzt besprochen beträgt der Gesamtbetrag 380,80 Euro.",
    "Gegenüber dem ursprünglichen Angebot sind es nur noch 380,80 Euro brutto.", "Jede Position kostet 95,20 Euro brutto.", "Wir überweisen Ihnen 190,40 Euro brutto zurück.", "Alt: 571,20 Euro brutto. Neu: 380,80 Euro brutto.",
    "Bei sechs Positionen beträgt die Umsatzsteuer 91,20 Euro, bei vier 60,80 Euro."])
def test_die_uebliche_antwort_auf_eine_korrektur_bleibt_stehen(satz):
    assert P.summen(satz, {}, korrektur()) == []


@pytest.mark.parametrize("satz", ["Vier Positionen zu je 80 Euro ergeben 330 Euro netto und 380,80 Euro brutto.", "Der Preis sinkt um 91,20 Euro auf 380,80 Euro brutto.", "Statt 380,80 Euro zahlen Sie jetzt 571,20 Euro brutto.",
                                  "Der frühere Gesamtbetrag von 380,80 Euro ändert sich.", "| Gesamtbetrag brutto | 455,60 Euro |", "Vorher waren es 380,80 Euro."])
def test_vertauschte_und_fremde_betraege_fallen_auf(satz):
    assert P.summen(satz, {}, korrektur())


@pytest.mark.parametrize("satz", ["4 × 45 Minuten = 3 Stunden", "45 Minuten + 30 Minuten = 1 Stunde 15 Minuten", "14 Tage + 7 Tage = 3 Wochen", "97,30 Franken + 7,88 Franken = 105,20 Franken", "1,200 + 300 = 1,500 euros", "600 + 600 = 1,2 km"])
def test_umrechnungen_und_rappen_sind_keine_rechenfehler(satz):
    assert P.nachgerechnet(satz) == []


@pytest.mark.parametrize("satz", ["Die Summe stimmt: 18.400 + 21.350 + 26.700 = 56.500", "Für 3 Nächte zahlen Sie 3 × 94 Euro = 292 Euro.", "500 - 120 = 480"])
def test_bestaetigte_oder_eingebettete_rechenfehler_fallen_auf(satz):
    assert P.nachgerechnet(satz)


@pytest.mark.parametrize("satz,erfunden", [("Danke, dass Sie sich Zeit für das Gespräch genommen haben.", True), ("Bezugnehmend auf unser Telefonat senden wir Ihnen die Unterlagen.", True), ("Bei Ihrem Besuch erhalten Sie den Schlüssel am Empfang.", False),
                                           ("Wir danken für Ihre Anmeldung und freuen uns auf Ihren Besuch.", False), ("Vielen Dank für Ihr Interesse an einer Besichtigung.", False)])
def test_erfundene_und_kuenftige_kontakte(satz, erfunden):
    assert bool(P.erfundener_kontakt(f"Sehr geehrte Frau Sand,\n\n{satz}\n\nMit freundlichen Grüßen", K.Lauf("Schreib Frau Sand eine Antwort.", HEUTE))) is erfunden


@pytest.mark.parametrize("frage", ["900 Euro in 3 Raten, jeden zweiten Monat, ab 01.02.2027", "1.200 Euro quartalsweise in 4 Raten ab 01.02.2027", "600 Euro in 3 Raten 14-tägig ab 01.02.2027", "1.200 Euro in 3 bis 6 Raten ab 01.02.2027?",
                                   "1.200 Euro zuzüglich Umsatzsteuer in 6 Raten ab 01.02.2027", "Die Arbeiten beginnen am 01.03.2027. Wir zahlen 9.000 Euro in 3 Raten.", "Mein erster Arbeitstag ist der 01.02.2027. Ich will 900 Euro in 3 Raten zurückzahlen.",
                                   "Wir treffen uns wöchentlich montags und mittwochs, erster Termin 04.01.2027, insgesamt 6 Termine.", "Ich zahle nicht 900 Euro in 3 Raten ab 01.02.2027, sondern alles auf einmal."])
def test_kein_plan_bei_unbekanntem_rhythmus_oder_fremdem_datum(frage):
    assert U.ratenplan(frage) == []


@pytest.mark.parametrize("text", ["Der Vertrag läuft vom 01.01.2022 bis zum 31.12.2024. Er verlängert sich um ein Jahr. Kündigungsfrist drei Monate.", "Arbeitsvertrag, unbefristet. Die Probezeit endet am 31.03.2027. Kündigungsfrist vier Wochen.",
                                  "Der Vertrag läuft bis zum 31.12.2028. Vermieter kündigen mit einer Frist von sechs Monaten, Mieter mit einer Frist von drei Monaten.", "Unbefristeter Vertrag. Der Aktionspreis endet am 30.06.2027. Die Kündigungsfrist beträgt einen Monat."])
def test_keine_frist_aus_fremden_saetzen_oder_zwei_fristen(text):
    assert U.fristen_einer_datei(text, HEUTE) == []


def test_das_neue_vertragsende_der_person_verdraengt_das_alte():
    gespraech = "Mein Mietvertrag läuft bis zum 31.12.2027, Kündigungsfrist drei Monate. Bis wann muss ich kündigen?"
    b = U.befunde("Ich habe mich vertan, der Vertrag läuft bis zum 31.12.2028. Bis wann muss ich kündigen?", "", HEUTE, "", gespraech)
    assert len(b) == 1 and "30.09.2028" in b[0], b


def test_bei_mehreren_prozentsaetzen_schweigt_die_pruefung():
    lauf = korrektur("Korrektur: es sind nur vier Regale. Und ziehen Sie 2 Prozent Skonto ab.")
    assert P.summen("Der Gesamtbetrag brutto beträgt 373,18 Euro.", {}, lauf) == []


@pytest.mark.parametrize("satz", ["wir danken für Ihre Bewerbung, mussten aber eine Entscheidung treffen.", "vielen Dank für Ihre Anmeldung, wir freuen uns auf Ihren Besuch.",
                                  "vielen Dank für Ihre Bewerbung, leider können wir Sie nicht zum Vorstellungsgespräch einladen."])
def test_kuenftige_oder_abgesagte_gespraeche_sind_nicht_erfunden(satz):
    assert not P.erfundener_kontakt(f"Sehr geehrte Frau Sand,\n\n{satz}\n\nMit freundlichen Grüßen", K.Lauf("Schreib Frau Sand eine Absage.", HEUTE))


def test_ein_anruf_im_auftrag_belegt_das_telefonat():
    brief = "Sehr geehrte Frau Sand,\n\nvielen Dank für das Telefonat.\n\nMit freundlichen Grüßen"
    assert not P.erfundener_kontakt(brief, K.Lauf("Frau Sand hat angerufen. Schreib ihr eine Bestätigung.", HEUTE)) and P.erfundener_kontakt(brief, K.Lauf("Schreib Frau Sand eine Bestätigung.", HEUTE))


@pytest.mark.parametrize("formel", ["=SUMMENPRODUKT(1/ZÄHLENWENN(A2:A10;A2:A10))", "SUMMEWENNS(Summenbereich;Suchbereich1;Kriterium1;…)", "SUMMEWENNS(B2:B9;A2:A9;…)"])
def test_gueltige_formeln_und_der_aufbau_in_worten_bleiben_stehen(formel):
    assert P.formeln(formel) == []


@pytest.mark.parametrize("frage,auswahl,bleibt", [
    ("Schreib eine Antwort auf diese Mail.", "Sehr geehrte Frau Kern,\nwann kommt die Ware?\nMit freundlichen Grüßen\nJan Lohse", True), ("Schreib für Frau Kern eine Zusage.", "", True), ("Schreib im Auftrag von Frau Kern eine Zusage.", "", True),
    ("Mach das höflicher.", "Hallo, schick das.\nViele Grüße\nPetra Kern", True), ("Schreib Frau Kern eine Zusage.", "", False), ("Schreib ans Team, dass Kollegin Kern krank ist.", "", False),
    ("Schreib ans Team, dass sie ausfällt.", "Ich bin krank.\nViele Grüße\nPetra Kern", False)])
def test_die_unterschrift_der_person_bleibt_die_eines_anderen_nicht(frage, auswahl, bleibt):
    for brief in ("Guten Tag,\n\ngern.\n\nMit freundlichen Grüßen\nPetra Kern", "Guten Tag,\n\ngern.\n\nMit freundlichem Gruß\n**Petra Kern**", "Guten Tag,\n\ngern.\n\nBeste Grüße, Petra Kern"):
        assert ("Petra Kern" in P.unterschrift(brief, frage, auswahl)) is bleibt, brief


@pytest.mark.parametrize("frage", ["5.000 Euro mit 20 % Anzahlung, den Rest in 4 Monatsraten ab 01.02.2027.", "10.000 Euro in 4 Monatsraten ab 01.02.2027 mit 5 % Zinsen.", "Rechnung vom 01.12.2026 über 900 Euro: Können wir die in 3 Raten zahlen?",
                                   "Die letzte der 4 Raten ist am 01.06.2027 fällig, zusammen 800 Euro.", "Ich habe 2 von 6 Raten bezahlt, zusammen 1.200 Euro, die erste am 01.10.2026.", "Ab dem 01.02.2027 soll Herr Kern drei Kunden beraten, Budget 3.000 Euro.",
                                   "Ab 01.02.2027 haben wir monatlich 2 Termine mit dem Betriebsrat.", "Der Kunde ist mit 2 Raten im Verzug, Vertrag vom 01.06.2026, offen sind 400 Euro.", "3.000 Euro in 3 Raten ab 31.02.2027"])
def test_kein_plan_wo_etwas_fehlt_oder_dazukommt(frage):
    assert U.ratenplan(frage) == []


@pytest.mark.parametrize("frage,teil", [("6 Raten, jeweils 200 Euro, erste Rate am 01.02.2027.", "zusammen 1.200,00 Euro"), ("3.000 Euro in 3 Jahresraten ab 01.02.2027", "01.02.2029"), ("900 Euro in 3 Raten jeweils zum Monatsende, erste am 28.02.2027.", "31.03.2027"),
                                        ("1'200 Franken in 3 Raten ab 01.02.2027", "400,00 Franken"), ("3.000 Euro in 3 Raten alle zwei Monate ab 01.02.2027", "01.06.2027")])
def test_plaene_mit_anderem_rhythmus_oder_betrag_je_rate(frage, teil):
    assert teil in U.ratenplan(frage)[0]


@pytest.mark.parametrize("text", ["Der Vertrag läuft bis zum 30.09.2024. Er verlängert sich um ein Jahr, wenn er nicht mit einer Frist von drei Monaten gekündigt wird.", "Der Vertrag läuft auf unbestimmte Zeit. Kündigungsfrist sechs Wochen zum Quartalsende.",
                                  "Mietvertrag: läuft bis zum 31.12.2028, Kündigungsfrist sechs Monate.\nWartungsvertrag: läuft bis zum 30.06.2027, Kündigungsfrist einen Monat.", "Die Kaution ist fest angelegt bis 31.12.2027. Kündigungsfrist drei Monate.",
                                  "Der Vertrag läuft bis zum 31. November 2027. Kündigungsfrist drei Monate.", "Die Probezeit gilt bis zum 31.03.2027. Kündigungsfrist zwei Wochen."])
def test_kein_tag_fuer_die_kuendigung_wenn_die_datei_ihn_nicht_eindeutig_hergibt(text):
    assert U.fristen_einer_datei(text, HEUTE) == []


def test_die_zahlungsfrist_ist_keine_kuendigungsfrist():
    text = "Rechnungen sind mit einer Zahlungsfrist von 14 Tagen zu begleichen. Der Vertrag läuft bis zum 30.09.2028. Kündigungsfrist: drei Monate zum Vertragsende."
    assert "30.06.2028" in U.fristen_einer_datei(text, HEUTE)[0]


@pytest.mark.parametrize("frage,ja", [("Wie hoch sind die Verzugszinsen zwischen Unternehmen in Deutschland?", True), ("Wie lang ist die Kündigungsfrist in der Probezeit in Deutschland?", True), ("Wie viele Stunden Pause gibt es bei 9 Stunden Arbeit?", True),
                                      ("Wie viele Stunden muss Anna noch arbeiten? Sie hat 31 von 40 Stunden Arbeitszeit geleistet.", False), ("Übersetze ins Englische: Die Gewährleistung beträgt zwei Jahre.", False),
                                      ("Ich komme zu spät ins Büro. Was muss ich meinem Chef schreiben?", False)])
def test_wortlaut_nur_bei_klaren_rechtsfragen(frage, ja):
    assert QP.rechtsfrage(frage, Q) is ja


@pytest.mark.parametrize("falsch,richtig,frage", [
    ("Die Rechnung: 100 + 20 = 130 Euro.", "Die Rechnung: 100 + 20 = 120 Euro.", "Was sind 100 Euro und 20 Euro zusammen? Zeig die Rechnung."),
    ("Sehr geehrte Frau Sand,\n\nvielen Dank für das Gespräch. Wir haben uns anders entschieden.\n\nMit freundlichen Grüßen", "Sehr geehrte Frau Sand,\n\nvielen Dank für Ihre Bewerbung. Wir haben uns anders entschieden.\n\nMit freundlichen Grüßen",
     "Schreib Frau Sand eine freundliche Absage auf ihre Bewerbung.")])
def test_der_kern_verlangt_den_neuen_versuch(falsch, richtig, frage):
    r = K.loese(skript({"aktion": "antwort", "art": "wissen", "text": falsch}, {"aktion": "antwort", "art": "wissen", "text": richtig}), frage, HEUTE)
    assert r["status"] == "answered" and richtig.split("\n")[2 if "\n" in richtig else 0][:30] in r["text"], r


def test_der_kern_haelt_eine_falsche_summe_nach_einer_korrektur_an():
    verlauf = [{"role": "user", "content": "Mach mir ein Angebot: sechs Positionen zu je 80 Euro netto, dazu 19 Prozent Umsatzsteuer."},
               {"role": "assistant", "content": "Brutto 571,20 Euro.", "rechenlog": [["prozent", ["aufschlag", "480", "19", "gesamtbetrag"], "gesamtbetrag = aufschlag von 480 bei 19 % = 571,20", {"faktoren": ["6", "80"]}]]}]
    texte = ["Der Gesamtbetrag brutto beträgt jetzt {=571.20*1.19} Euro.", "Der Gesamtbetrag brutto beträgt jetzt 380,80 Euro."]
    r = K.loese(skript(*({"aktion": "antwort", "art": "daten", "text": t} for t in texte)), "Korrektur: es sind nur vier Positionen.", HEUTE, verlauf=verlauf)
    assert r["status"] == "answered" and "380,80" in r["text"] and "679" not in r["text"], r


def test_lange_zahlenreihen_kosten_keine_zeit():
    import time

    t = time.monotonic()
    for text in ("1+1+" * 5000, "12 + 12 + " * 2000 + "= 5", "- 12,50\n" * 2500, "Betrag 100,00 Euro netto " * 700):
        P.nachgerechnet(text)
        P.summen(text, {}, korrektur())
    assert time.monotonic() - t < 3
