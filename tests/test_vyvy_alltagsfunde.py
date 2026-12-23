"""Allgemeine Fehler aus dem Alltagstest vom 23.12.2026 (research/results/alltag-2026-12-23.json) und der Durchsicht danach. Zahlen und Namen dieses Tests stehen nur hier."""

import datetime as dt
import re
from decimal import Decimal as D

import pytest

from vyvy_core import ai_act, dialog
from vyvy_core import buerodatei as B
from vyvy_core import bueroweg as BW
from vyvy_core import geschuetzt as G


@pytest.mark.parametrize("wort", ["Bruttobetrag", "Bruttosumme", "Bruttopreis", "brutto"])
def test_brutto_wird_auch_in_zusammensetzungen_erkannt(wort):
    assert re.search("(?i)" + G._BEDEUTUNG_WORT["brutto"], f"Der {wort} beträgt 83,30 Euro.")
    assert re.search("(?i)" + G._BEDEUTUNG_WORT["netto"], f"Der {wort.replace('rutto', 'netto').replace('Bn', 'N').replace('bn', 'n')} beträgt 70,00 Euro.")


def test_bruttolohn_ist_kein_betrag_mit_umsatzsteuer():
    assert not re.search("(?i)" + G._BEDEUTUNG_WORT["brutto"], "Der Bruttolohn beträgt 3.100 Euro.")


@pytest.mark.parametrize("satz", ["im Vergleich zum vorherigen Angebot", "die vorherige Summe"])
def test_vorherig_heisst_frueher(satz):
    assert G._FRUEHER.search(satz)


def test_e_rechnung_nennt_menge_und_preis_beim_namen():
    v, k = B.Partei("Muster Süd GmbH", "Weg 1", "80331", "München", "DE"), B.Partei("Beispiel Nord", "Weg 2", "24103", "Kiel", "DE")
    r = B.Rechnung("RE-9", dt.date(2026, 12, 1), "CHF", v, k, [B.Position("Beratung", D("7.50"), D("90.00"), D("8.1")), B.Position("Schrauben", D(300), D("12.50"), D(19), D(100))])
    t = BW._rechnung(r)
    assert "Beratung: Menge 7,5 × Einzelpreis 90,00 CHF = 675,00 CHF netto, 8,1 % Umsatzsteuer" in t, t
    assert "Schrauben: Menge 300 × Einzelpreis 12,50 CHF je 100 = 37,50 CHF netto, 19 % Umsatzsteuer" in t, t


@pytest.mark.parametrize("satz,auftrag", [("Der Betrag von 960 Euro soll in 4 Raten bezahlt werden, die erste am 01.03.2027. Schreib die Termine auf.", False),
                                          ("Die Miete muss bis zum Dritten überwiesen werden. Wie viele Tage sind das noch?", False), ("Überweise 960 Euro an die Vermieterin.", True)])
def test_ein_zahlungsplan_ist_kein_zahlungsauftrag(satz, auftrag):
    nur_system, _, regel = dialog.waehle_weg(type("A", (), {"today": staticmethod(lambda: dt.date(2026, 12, 23))})(), satz, "zentral", False)
    assert (regel == "aufgabe_oder_ausfuehrung") is auftrag and nur_system is auftrag


def test_kreditablehnung_braucht_einen_beleg_in_der_frage():
    assert not ai_act.credit_cue("Der Betrag soll in 4 Raten bezahlt werden. Schreib die Termine auf.")
    assert ai_act.credit_cue("Ist Frau Sommer kreditwürdig genug für Ratenzahlung?") and ai_act.credit_cue("Wird er zuverlässig zahlen?")
    assert ai_act.credit_cue("Herr Brink möchte in Raten kaufen, geht das gut?") and ai_act.credit_cue("Er will auf Rechnung kaufen, kann ich ihm trauen?")
