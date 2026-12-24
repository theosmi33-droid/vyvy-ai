"""Eine Antwort, die dieselbe Sache erst bestätigt und dann falsch nennt (live gefunden am 24.12.2026)."""

import pytest

from vyvy_core.befundabgleich import selbstwiderspruch, steuerprobe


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


@pytest.mark.parametrize("text", [
    "Bei sechs Stunden zu je 120 Euro ergibt sich ein Gesamtbetrag netto von 720 Euro. Die Umsatzsteuer beträgt 114 Euro, sodass der Rechnungsbetrag brutto 714 Euro ausmacht.",
    "Der Gesamtbetrag netto ist 360 Euro. Die Umsatzsteuer beträgt 684 Euro, der Gesamtbetrag brutto 428,40 Euro.",
    "*   Netto-Betrag: 270,00 Franken\n*   MWST (8,1 %): 20,79 Franken\n*   **Gesamtbetrag brutto: 291,87 Franken**",
])
def test_netto_und_steuer_muessen_brutto_ergeben(text: str) -> None:
    """Lauf 51476605409: Jede Zahl war für sich gerechnet, die Steuer aber aus der alten Menge."""
    assert steuerprobe(text)


@pytest.mark.parametrize("text", [
    "Netto 720,00 Euro, Umsatzsteuer 136,80 Euro, brutto 856,80 Euro. Vorher waren es netto 600,00 Euro und brutto 714,00 Euro.",
    "Der Gesamtbetrag netto beträgt 270,00 Franken. Davon sind 21,87 Franken Umsatzsteuer (8,1 %), sodass der Gesamtbetrag brutto 291,87 Franken ausmacht.",
    "Netto 100,00 Euro, dazu 19,00 Euro Umsatzsteuer, abzüglich 10,00 Euro Gutschrift sind brutto 109,00 Euro.",
    "Der Nettobetrag ist 100,00 Euro und der Bruttobetrag 119,00 Euro.",
    "Rechnung 2026-411 über 1.250,00 Euro, fällig am 30.11.2026.",
])
def test_was_aufgeht_oder_mehr_enthaelt_bleibt(text: str) -> None:
    assert not steuerprobe(text)


def test_eine_steuer_ueber_jedem_steuersatz_wird_beanstandet_auch_wenn_die_summe_aufgeht():
    """Versuch zum Nachdenken, 24.12.2026: In einem Angebot stand der Bruttobetrag als Mehrwertsteuer, und die Summe ging trotzdem auf."""
    assert "höher als jeder Steuersatz" in steuerprobe("Preis: 900,00 € netto zzgl. 1071,00 € MwSt. = 1971,00 € brutto")[0]
    assert not steuerprobe("Netto 900,00 Euro, Mehrwertsteuer 171,00 Euro, brutto 1.071,00 Euro.")
    assert not steuerprobe("Netto 100,00 Euro, Umsatzsteuer 27,00 Euro, brutto 127,00 Euro.")
