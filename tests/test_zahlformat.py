"""Zahlen in deutscher, österreichischer und Schweizer Schreibweise und Einheiten (Reuse before Build, 17.12.2026: Babel für die Trennzeichen, Pint für Einheiten)."""

from decimal import Decimal

import pytest

from vyvy_core import kern as K
from vyvy_core import tools as T
from vyvy_core import zahlformat as Z


@pytest.mark.parametrize("text,erwartet", [
    ("Der Betrag beträgt CHF 1'250.50 netto.", ["1250.50"]),
    ("Betrag: 1 250,50 € (Österreich)", ["1250.50"]),
    ("Betrag: 1 250,50 €", ["1250.50"]),
    ("Rechnung über 1.250,50 Euro", ["1250.50"]),
    ("12’345 Franken", ["12345"]),
    ("Fr. 12.80 und CHF 250.50", ["12.80", "250.50"]),
    ("1’250’000.5", ["1250000.5"]),
    ("7.450 Euro, 3,2 Prozent", ["7450", "3.2"]),
    ("4 120 Stück", ["4", "120"]),  # a plain space between digits is no thousands separator without a decimal comma
    ("210 km, 340 km und 95 km", ["210", "340", "95"]),
])
def test_numbers_are_read_in_german_austrian_and_swiss_notation(text, erwartet):
    """Measured before the change: "CHF 1'250.50" was read as 1 and 250, "1 250,50 €" as 1 and 250,50."""
    assert [str(x) for x in Z.zahlen(text)] == erwartet
    assert T.numbers_in_text(text) == {Decimal(x) for x in erwartet}


def test_the_separators_are_those_of_cldr_not_a_guess():
    pytest.importorskip("babel")
    for locale in ("de_DE", "de_AT", "de_CH"):
        from babel.numbers import get_decimal_symbol, get_group_symbol

        assert (get_group_symbol(locale), get_decimal_symbol(locale)) == Z._CLDR[locale], locale  # the fallback table cannot drift from Babel
        assert Z.symbole(locale) == Z._CLDR[locale]


def test_a_swiss_figure_in_an_answer_is_checked_against_the_sources_by_value():
    """"1'250.50" in the answer and "1.250,50" in the request are the same number."""
    from vyvy_core import verify as V

    assert V.unsupported("Der Betrag ist CHF 1'250.50.", "Die Rechnung lautet auf 1.250,50 Franken.")["ok"]
    assert not V.unsupported("Der Betrag ist CHF 1'250.60.", "Die Rechnung lautet auf 1.250,50 Franken.")["ok"]


def test_the_units_of_an_answer_are_checked_by_pint_against_the_calculation():
    """Auditor 17.12.2026: "2,5 × 48 × 12 = 1.440 kg, das sind 120 Tonnen" passed because 120 is a correct intermediate result (kg per pallet) and the unit was not read."""
    pytest.importorskip("pint")
    f = "Ein Karton wiegt 2,5 kg, auf eine Palette passen 48 Kartons, es sind 12 Paletten. Wie schwer ist die gesamte Lieferung in Tonnen?"
    lauf = lambda: K.Lauf(anfrage=f, heute="2026-12-17")  # noqa: E731
    for ok in ("Die gesamte Lieferung wiegt 1,44 Tonnen.", "1.440 kg sind 1,44 Tonnen.", "Eine Palette wiegt 120 kg."):
        assert K.einheit_passt(ok, lauf()) == [], ok
    for falsch in ("2,5 × 48 × 12 = 1.440 kg, das sind 120 Tonnen.", "Die Lieferung wiegt 1.440 Tonnen."):
        assert K.einheit_passt(falsch, lauf()), falsch
    assert K.einheit_passt("Ein Elefant wiegt 5 Tonnen.", K.Lauf(anfrage="Wie schwer ist ein Elefant?", heute="2026-12-17")) == []  # no quantity in the request: nothing judged
    assert K.mengen("2,5 kg, 1,44 Tonnen, 190,9 km") == [(Decimal("2.5"), "kilogram"), (Decimal("1.44"), "metric_ton"), (Decimal("190.9"), "kilometer")]
