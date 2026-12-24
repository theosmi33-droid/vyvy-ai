"""Eine Antwort, die dieselbe Sache erst bestätigt und dann falsch nennt (live gefunden am 24.12.2026)."""

import pytest

from vyvy_core.befundabgleich import selbstwiderspruch


@pytest.mark.parametrize("text", [
    "Ja, die MwSt. ist korrekt: 19 % von 255,80 EUR ergeben 48,60 EUR, aber die Rechnung weist 60,00 EUR aus. Die MwSt.-Angabe ist also falsch, aber der Gesamtbetrag stimmt.",
    "Ja, die Summe stimmt. Zusammengezählt sind es 120,00 Euro. Die Summe von 140,00 Euro ist damit nicht richtig.",
])
def test_erst_richtig_dann_falsch_wird_beanstandet(text: str) -> None:
    assert selbstwiderspruch(text)


@pytest.mark.parametrize("text", [
    "Ja, die MwSt. ist korrekt: 19 % von 255,80 EUR ergeben 48,60 EUR.",
    "Ja, die Rechnung stimmt, nur die Anfahrt ist falsch.",
    "Ja, die Summe stimmt. Die Kundennummer ist falsch.",
    "Nein, die Steuer stimmt nicht. Die Steuer ist falsch berechnet.",
    "Ja, die Summe stimmt. Wenn ein Posten fehlt, wäre die Summe falsch.",
    "Ja, das mache ich.",
    "",
])
def test_was_sich_nicht_widerspricht_bleibt(text: str) -> None:
    assert not selbstwiderspruch(text)
