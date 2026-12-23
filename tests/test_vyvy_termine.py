"""Termine, die aus Frage und Datei folgen (vyvy_core/termine.py). Eigene Belege, Verträge und Tage; heute ist Mittwoch, der 23.12.2026."""

import pytest

from vyvy_core import termine as T

HEUTE = "2026-12-23"
RECHNUNG = "Rechnung RE-71 vom 09.12.2026\nGesamtbetrag 412,00 EUR\nZahlbar innerhalb von 30 Tagen."
KURS = "Anmeldung bestätigt\nWorkshop Datenschutz am Dienstag, 09.03.2027 in Fulda\nKostenfreie Absage bis vier Wochen vor dem Workshop, danach 50 %."
ARBEIT = "Arbeitsvertrag\nBeginn: 01.03.2024, Probezeit drei Monate\nIn der Probezeit beträgt die Kündigungsfrist zwei Wochen.\nDanach beträgt die Kündigungsfrist zwei Monate, jeweils auf das Ende eines Monats."


@pytest.mark.parametrize("frage,unterlagen,teil", [
    ("Und wann ist das fällig?", RECHNUNG, "Freitag, 08.01.2027"), ("Bis wann müssen wir zahlen?", "Rechnungsdatum: 01.12.2026\nZahlungsziel 14 Tage netto", "15.12.2026"), ("Bis wann könnten wir noch gratis absagen?", KURS, "Dienstag, 09.02.2027"),
    ("Bis wann muss die Meldung raus?", "Die Meldung ist spätestens 10 Tage vor dem 01.03.2027 einzureichen.", "19.02.2027"), ("Wenn ich am 20. Januar kündige, wann ist mein letzter Arbeitstag?", ARBEIT, "Mittwoch, 31.03.2027"),
    ("Ich kündige noch vor Silvester, wann bin ich raus?", ARBEIT, "Sonntag, 28.02.2027"), ("Wir kündigen am 15.02.2027, wann endet es?", "Kündigung mit einer Frist von sechs Wochen zum Quartalsende.", "31.03.2027"),
    ("Die nächsten 2 Termine bitte.", "Der Stammtisch ist ab Februar jeweils am ersten Montag des Monats.", "01.02.2027; 01.03.2027"), ("Wann sind die nächsten drei Sitzungen?", "Sitzungen immer am letzten Mittwoch des Monats.", "30.12.2026; 27.01.2027; 24.02.2027")])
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
    assert [d.isoformat() for d, _, _ in T.kommende_tage("ab 12.1. und am 7. Jänner", HEUTE)] == ["2027-01-12", "2027-01-07"]
    assert T.kommende_tage("am 15.12. gekündigt", HEUTE) is None and T.kommende_tage("am 31.11.2027", HEUTE) is None and T.kommende_tage("kein Tag", HEUTE) == []
    assert T.tage_im_text("Betrag 12,50 und 1.250 und Punkt 3.2 im Text", HEUTE) == []


# ---- Funde der unabhängigen Durchsicht vom 23.12.2026: In jedem dieser Fälle hatte die erste Fassung einen falschen Tag gerechnet
R = "Rechnung RE-77\nRechnungsdatum: 09.12.2026\n"
BEIDE = "Die Kündigungsfrist beträgt für beide Seiten drei Monate zum Monatsende."
ZAHLEN, KUENDIGE = "Bis wann müssen wir zahlen?", "Ich kündige heute. Wann ist Schluss?"


@pytest.mark.parametrize("frage,unterlagen", [
    *((ZAHLEN, R + x) for x in ("Zahlbar 30 Tage Ende des Monats.", "Zahlbar 30 Tage zum Monatsende", "Zahlbar 14 Tage nach Monatsende.", "Zahlbar 14 Tage nach Abnahme.", "Zahlbar innerhalb von 14 Tagen nach Leistungserbringung.", "Zahlbar 14 Tage ab Zustellung.", "2 % Skonto innerhalb 10 Tagen ab Lieferdatum",
                               "Nach Zahlung des Kaufpreises gilt eine Garantie von 24 Monaten.", "Zahlungsziel 14 Tage, für Neukunden 7 Tage", "Zahlbar innerhalb von 14 Tagen, bis 31.12.2026", "Zahlbar sofort ohne Abzug, spätestens in 14 Tagen", "Zahlungsziel 14 Tage\nZahlungsziel 30 Tage",
                               "Der Betrag wird in 14 Tagen per Lastschrift abgebucht.")),
    (ZAHLEN, "Rechnung für den Zeitraum vom 01.11.2026 bis 30.11.2026\nZahlbar innerhalb von 14 Tagen."), (ZAHLEN, "Rechnung gemäß Angebot vom 20.11.2026\nZahlbar innerhalb von 14 Tagen."),
    (ZAHLEN, "Rechnung Nr. 12 vom 09.12.2026, zahlbar innerhalb von 14 Tagen\n\nRechnungsdatum: 01.12.2026, sofort fällig"), (ZAHLEN, "Angebot, Zahlung 30 Tage ab Rechnungsdatum\n\nRechnung RE-5 vom 09.12.2026\nzahlbar sofort"),
    (ZAHLEN, "2. Mahnung\nDatum: 20.12.2026\nRechnung RE-5 vom 02.11.2026\nletzte Frist: Zahlung innerhalb von 10 Tagen"), (ZAHLEN, "Gutschrift zu Rechnung RE-5 vom 02.11.2026\nZahlung erfolgt innerhalb von 14 Tagen"),
    ("Ich habe am 15.12. gekündigt. Wann ist mein letzter Tag?", BEIDE), ("Herr Beck hat am 22.12. gekündigt, wann ist Schluss?", BEIDE), ("Ich möchte zum 30.06.2027 kündigen. Bis wann muss ich kündigen?", BEIDE), ("Ich will zum 31.3. raus, wann kündige ich?", BEIDE),
    ("Ich habe am 01.02.2020 angefangen und will jetzt kündigen, wann ist Schluss?", BEIDE), ("Und wenn ich erst im März kündige?", BEIDE), ("Ich kündige jetzt doch nicht, aber vielleicht im März. Wann wäre Schluss?", BEIDE), ("Und wenn mein Chef heute kündigt?", BEIDE),
    ("Ich bin noch in der Probezeit und kündige heute, wann ist Schluss?", ARBEIT), (KUENDIGE, ARBEIT.replace("01.03.2024", "01.11.2026")), (KUENDIGE, ARBEIT.replace("Beginn: 01.03.2024, ", "")),
    *((KUENDIGE, f"{BEIDE}\n{x}") for x in ("Die Kündigung ist erstmals zum 31.12.2027 möglich.", "Mindestlaufzeit bis 31.12.2028.", "Beide Seiten verzichten zwei Jahre auf die Kündigung.", "Der Vertrag ist befristet bis 30.06.2027.", "Der Vertrag läuft bis zum 30.09.2028.",
                                            "Die Kündigung muss bis zum dritten Werktag des Monats zugehen.")),
    ("Ich kündige am 15.01.2027, wann ist Schluss?", "Kündigungsfrist: vier Wochen zum 15. oder zum Ende eines Kalendermonats"), ("Wir als Vermieter kündigen heute, wann ist Schluss?", "Mieter kündigen mit drei Monaten zum Monatsende.\nFür den Vermieter gilt eine Frist von sechs Monaten."),
    ("Mein Chef hat mir heute gekündigt, wann ist Schluss?", "Der Arbeitnehmer kann mit einem Monat zum Monatsende kündigen."), (KUENDIGE, f"{BEIDE}\n[gekürzt]")])
def test_ein_satz_ausserhalb_der_bekannten_form_heisst_schweigen(frage, unterlagen):
    assert T.zeilen(frage, unterlagen, HEUTE) == []


REIHE = "Wann sind die nächsten Sitzungen?"


@pytest.mark.parametrize("frage,unterlagen", [
    *((REIHE, x) for x in ("Sitzung alle zwei Monate, jeweils am letzten Mittwoch des Monats", "Sitzung vierteljährlich, jeweils am letzten Mittwoch des Monats", "Sitzung am ersten Montag im Monat, ausgenommen Jänner", "Sitzung am letzten Mittwoch des Monats. Die Dezembersitzung entfällt.",
                          "Sitzung am letzten Mittwoch des Monats bis Juni 2026", "Sitzung am ersten Montag im Monat außer in den Schulferien", "Sitzung am ersten Freitag im Monat, erstmals am 05.03.2027", "Sitzung ab dem 01.04.2027 am ersten Montag im Monat",
                          "Sitzung ab 15. Februar am ersten Montag im Monat", "Restmüll am ersten Dienstag im Monat", "Sitzung am ersten Freitag im Monat", "Sitzung am ersten Montag im Monat und am letzten Freitag des Monats")),
    ("Wann waren die letzten drei Sitzungen?", "Sitzung am letzten Mittwoch des Monats")])
def test_eine_reihe_mit_ausnahme_wird_nicht_gerechnet(frage, unterlagen):
    assert T.zeilen(frage, unterlagen, HEUTE) == []


def test_das_ab_einer_anderen_sache_verschiebt_die_reihe_nicht():
    assert "04.01.2027; 01.02.2027" in T.zeilen("Wann sind die nächsten zwei Hausversammlungen?", "Die Miete wird ab Mai erhöht.\nHausversammlung jeweils am ersten Montag im Monat", HEUTE)[0]


@pytest.mark.parametrize("frage,unterlagen,teile", [
    ("Bis wann mit Skonto?", "Rechnungsdatum: 14.12.2026\nBei Zahlung innerhalb von 8 Tagen 3 % Skonto, 30 Tage netto.", ["Skonto (vom Programm gerechnet): 3 % bei Zahlung innerhalb von 8 Tagen ab Rechnungsdatum 14.12.2026, also bis Dienstag, 22.12.2026.", "Mittwoch, 13.01.2027"]),
    ("Bis wann gratis stornieren?", "Tagung Brandschutz am 11.05.2027 in Linz\nStornierung: bis drei Wochen vor Tagungsbeginn kostenfrei,\ndanach 80 %.", ["Dienstag, 20.04.2027"]),
    ("Wann bin ich raus, wenn ich morgen kündige?", "Die Kündigungsfrist beträgt für beide Seiten\neinen Monat zum Monatsende.", ["Sonntag, 31.01.2027"])])
def test_skonto_seminarbeginn_und_umbrochene_zeilen(frage, unterlagen, teile):
    z = T.zeilen(frage, unterlagen, HEUTE)
    assert len(z) == len(teile) and all(t in x for t, x in zip(teile, z)), z


LISTE = "[Blatt1]\n| Zeile | A | B | C |\n| 1 | Kunde | Fällig am | Offen |\n| 2 | Holzer | 15.12.2026 | 210,50 |\n| 3 | Beck | 05.01.2027 | 99 |\n| 4 | Summe |  | 309,50 |"


def test_ueberfaellige_posten_nur_aus_einer_klaren_liste():
    assert T.ueberfaellige_posten("Was ist überfällig?", LISTE, HEUTE) == ["Überfällig am 23.12.2026 (vom Programm gerechnet, die älteste zuerst): Holzer: offen 210,50, fällig am 15.12.2026. Zusammen 210,50 in 1 Posten."]
    assert T.ueberfaellige_posten("Wer ist der Kunde?", LISTE, HEUTE) == [] == T.ueberfaellige_posten("Was ist überfällig?", LISTE.replace("210,50 |\n", "strittig |\n"), HEUTE)
    assert T.ueberfaellige_posten("Was ist überfällig?", LISTE.replace("15.12.2026", "bald"), HEUTE) == [] == T.ueberfaellige_posten("Was ist überfällig?", f"{LISTE}\n\n{LISTE}", HEUTE) == T.zeilen("Was ist überfällig?", LISTE + "\n[gekürzt]", HEUTE)


def _liste(kopf, *zeilen):
    return "\n".join(["| Zeile | " + " | ".join("ABCDEF"[:len(kopf)]) + " |", *(f"| {i} | " + " | ".join(z) + " |" for i, z in enumerate((kopf, *zeilen), 1))])


@pytest.mark.parametrize("liste", [
    _liste(("Kunde", "Fällig am", "Offen seit"), ("Beck", "01.12.2026", "22"), ("Auer", "01.11.2026", "52")), _liste(("Kunde", "Fällig am", "Offen?"), ("Beck", "01.12.2026", "1"), ("Auer", "01.11.2026", "0")),
    _liste(("Kunde", "Fällig am", "Offen"), ("Beck", "01.12.2026", "500,00 €"), ("Auer", "01.11.2026", "CHF 400")), _liste(("Kunde", "Währung", "Fällig am", "Offen"), ("Beck", "EUR", "01.12.2026", "500"), ("Auer", "CHF", "01.11.2026", "400")),
    _liste(("Kunde", "Fällig am", "Offen", "Notiz"), ("Beck", "01.12.2026", "500", "gestundet bis 31.01.2027"), ("Auer", "01.11.2026", "400", "")), _liste(("Kunde", "Fällig", "Offen"), ("Beck", "15.6.", "500"), ("Auer", "01.11.2026", "400"))])
def test_eine_unklare_liste_wird_nicht_summiert(liste):
    assert T.zeilen("Was ist überfällig?", liste, HEUTE) == []


def test_ein_kunde_der_total_heisst_ist_keine_summenzeile():
    z = T.zeilen("Was ist überfällig?", _liste(("Fällig am", "Kunde", "Offen"), ("01.12.2026", "Total Deutschland GmbH", "500"), ("01.11.2026", "Gesamtverband Bau e.V.", "400"), ("", "Summe", "900")), HEUTE)
    assert "Gesamtverband Bau e.V.: offen 400,00" in z[0] and "Zusammen 900,00 in 2 Posten" in z[0]
