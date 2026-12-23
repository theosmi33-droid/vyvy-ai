"""Rechnungen im Text des Modells: Die Schreibweise wird berichtigt, die Zahlen prüft weiter der Kern."""

from types import SimpleNamespace

import pytest

from vyvy_core import antwortpruefung as P
from vyvy_core import rechenschrift as R

VERLAUF = [{"role": "user", "content": "5 Stunden zu 120 Euro"}, {"role": "tool", "content": "brutto = aufschlag von 600 bei 19 % = 714"}, {"role": "tool", "content": "rechne: netto_summe = 5*120 = 600"}]


@pytest.mark.parametrize("roh,neu", [
    ("{=rechne(brutto, (5*120)*1,19)}", "{=(5*120)*1,19}"), ("{=rechne(250 * (1 + 8,1/100))}", "{=250 * (1 + 8,1/100)}"), ("{=brutto: 480*1,19}", "{=480*1,19}"),
    ("{=prozent(aufschlag, 310, 19, brutto)}", "{=310*(1+19/100)}"), ("{=prozent(anteil, 200, 8)}", "{=200*8/100}"), ("{=brutto}", "{=714}"), ("{=netto_summe}", "{=600}"),
    ("{=mwst}", "{=mwst}"), ("{=412,35/1828,24*100}", "{=412,35/1828,24*100}"), ("{=11.01.2027 + 3 Wochen}", "{=11.01.2027 + 3 Wochen}"), ("kein Ausdruck {x}", "kein Ausdruck {x}")])
def test_nur_die_form_aendert_sich(roh, neu):
    assert R.normalisiere(f"Das sind {roh} Euro.", VERLAUF) == f"Das sind {neu} Euro."


DATEN = "Kalenderwoche 50/2026: Montag, 07.12.2026 bis Sonntag, 13.12.2026; das ist die Woche des Beginns. Fertigstellung mit der genannten Dauer (drei Wochen) ab Wochenbeginn: bis Sonntag, 27.12.2026, Kalenderwoche 52"


@pytest.mark.parametrize("antwort,gut", [("Etwa ab Montag, 14.12.2026 (KW 51/2026).", False), ("Ungefähr bis 27.12.2026.", True), ("Voraussichtlich Ende KW 52.", True), ("Das hängt vom Wetter ab.", True)])
def test_das_gerechnete_ende_gilt(antwort, gut):
    lauf = SimpleNamespace(daten=DATEN, anfrage="Wann ist das Bad fertig?")
    assert (P.ende_uebergangen(antwort, lauf) == []) is gut
