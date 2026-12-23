"""Termine, die aus Frage und Datei folgen (vyvy_core/termine.py). Eigene Belege, Verträge und Tage; heute ist Mittwoch, der 23.12.2026."""

import pytest

from vyvy_core import termine as T

HEUTE = "2026-12-23"
RECHNUNG = "Rechnung RE-71 vom 09.12.2026\nGesamtbetrag 412,00 EUR\nZahlbar innerhalb von 30 Tagen."
KURS = "Anmeldung bestätigt\nWorkshop Datenschutz am Dienstag, 09.03.2027 in Fulda\nKostenfreie Absage bis vier Wochen vor dem Workshop, danach 50 %."
ARBEIT = "Arbeitsvertrag\nIn der Probezeit beträgt die Kündigungsfrist zwei Wochen.\nDanach beträgt die Kündigungsfrist zwei Monate, jeweils auf das Ende eines Monats."


@pytest.mark.parametrize("frage,unterlagen,teil", [
    ("Und wann ist das fällig?", RECHNUNG, "Freitag, 08.01.2027"), ("Bis wann müssen wir zahlen?", "Rechnungsdatum: 01.12.2026\nZahlungsziel 14 Tage netto", "15.12.2026"), ("Bis wann könnten wir noch gratis absagen?", KURS, "Dienstag, 09.02.2027"),
    ("Bis wann muss die Meldung raus?", "Die Meldung ist spätestens 10 Tage vor dem 01.03.2027 einzureichen.", "19.02.2027"), ("Wenn ich am 20. Januar kündige, wann ist mein letzter Arbeitstag?", ARBEIT, "Mittwoch, 31.03.2027"),
    ("Ich kündige noch vor Silvester, wann bin ich raus?", ARBEIT, "Sonntag, 28.02.2027"), ("Wir kündigen am 15.02.2027, wann endet es?", "Kündigung mit einer Frist von sechs Wochen zum Quartalsende.", "31.03.2027"),
    ("Die nächsten 2 Termine bitte.", "Der Stammtisch ist ab Februar jeweils am ersten Montag des Monats.", "01.02.2027; 01.03.2027"), ("Wann sind die nächsten drei Sitzungen?", "Sitzungen immer am letzten Freitag des Monats.", "25.12.2026; 29.01.2027; 26.02.2027")])
def test_eindeutige_termine(frage, unterlagen, teil):
    z = T.zeilen(frage, unterlagen, HEUTE)
    assert len(z) == 1 and teil in z[0], z


@pytest.mark.parametrize("frage,unterlagen", [
    ("Wann ist das fällig?", "Rechnung RE-71 vom 09.12.2026. Zahlbar 14 Tage nach Erhalt."), ("Wann ist das fällig?", "Rechnung RE-71 vom 09.12.2026. Zahlbar in 10 bis 14 Tagen oder nach Absprache, 20 Tage netto."),
    ("Wann ist das fällig?", "Rechnung A vom 09.12.2026, zahlbar in 14 Tagen.\nRechnung B vom 10.12.2026, zahlbar in 14 Tagen."), ("Wann ist das fällig?", "Zahlbar innerhalb von 14 Tagen."),
    ("Bis wann können wir absagen?", "Kostenfreie Absage bis vier Wochen vor dem Workshop.\nWorkshop am 09.03.2027 und am 16.03.2027"), ("Bis wann kündigen?", "Kündigung sechs Wochen vor Ablauf der Laufzeit. Vertrag vom 01.02.2024."),
    ("Wenn ich kündige, wann bin ich raus?", ARBEIT), ("Ich kündige am 20.01.2027.", "Vermieter kündigen mit sechs Monaten zum Monatsende. Mieter kündigen mit drei Monaten zum Monatsende."),
    ("Ich kündige noch dieses Jahr, wann endet es?", "Kündigungsfrist eine Woche zum Monatsende."), ("Wer war dabei?", "Sitzungen immer am letzten Freitag des Monats."),
    ("Wann ist Sitzung?", "Sitzungen am ersten Montag des Monats, Vorstand am letzten Freitag des Monats."), ("Bis wann?", "Einspruch einen Monat nach Bekanntgabe. Bescheid vom 16.12.2026.")])
def test_ohne_eindeutigen_bezug_rechnet_das_programm_nichts(frage, unterlagen):
    assert T.zeilen(frage, unterlagen, HEUTE) == []


def test_tage_ohne_jahr_und_unmoegliche_tage():
    assert [d.isoformat() for d, _, _ in T.tage_im_text("ab 12.1. und am 7. Jänner, nicht am 31.11.2027", HEUTE, kuenftig=True)] == ["2027-01-12", "2027-01-07"]
    assert [d.isoformat() for d, _, _ in T.tage_im_text("Betrag 12,50 und 1.250 und Punkt 3.2 im Text", HEUTE)] == []
