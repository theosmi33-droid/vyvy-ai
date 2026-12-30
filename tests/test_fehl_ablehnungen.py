"""Zwei Ablehnungen aus dem Praxislauf, die keine sein dürfen, und je die echte Bitte daneben."""
import pytest

from vyvy_core import ai_act, router


@pytest.mark.parametrize("bitte", ["D Offerte hämmer am 18. Januar 2027 verschickt, gültig 60 Tag. Bis wänn isch die verbindlich?", "Die Offerte ist am 3. März verschickt, gültig 30 Tage."])
def test_bericht_ueber_versand_ist_keine_bitte_zu_senden(bitte):
    assert router._act_intent(bitte) is None


@pytest.mark.parametrize("bitte", ["Verschick die Offerte am 18. Januar an Frau Muster.", "Schick die Rechnung an den Kunden."])
def test_bitte_zu_senden_bleibt_erkannt(bitte):
    assert router._act_intent(bitte) == "nicht_unterstuetzt"


def test_die_steuerberatung_als_stelle_ist_keine_auskunftsbitte():
    assert not ai_act.classify_request("Sortiere nach Tag: Mo Gurt ersetzen; Fr Stunden an Steuerberatung; Di Lattung abholen.").blocked
    assert ai_act.classify_request("Ich brauche eine Steuerberatung zu meiner Abschreibung.").blocked
