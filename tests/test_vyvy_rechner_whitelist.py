"""Der Rechner von safe_eval (simpleeval mit fester Whitelist): was er rechnet und was er nie auswertet."""

from decimal import Decimal

import pytest

from vyvy_core import tools as T

D = Decimal
ERLAUBT = {D(100), D(19), D(980)}


@pytest.mark.parametrize("ausdruck", [
    "(1).real", "[1, 2][0]", "'abc'", "True", "None", "980 if 1 else 2", "980 < 1000", "980 ** 2", "980 % 7", "980 // 7", "+980", "__import__('os')", "980; 100",
    "lambda: 1", "[x for x in (1, 2)]", "durchschnitt()", "summe(a=980)", "980 and 100", "f'{980}'",
])
def test_alles_ausser_zahlen_grundrechenarten_klammern_namen_und_vier_funktionen_wird_nie_ausgewertet(ausdruck):
    with pytest.raises(ValueError):
        T.safe_eval(ausdruck, {"gesamt": D(5)}, ERLAUBT)


def test_ein_name_ohne_wert_und_ein_funktionsname_allein_sind_kein_ergebnis():
    for ausdruck in ("unbekannt * 2", "_summe", "_mittel + 1"):
        with pytest.raises(ValueError):
            T.safe_eval(ausdruck, {"gesamt": D(5)}, ERLAUBT)


def test_die_rechnung_bleibt_exakt_in_decimal_und_durch_null_ist_ein_fehler():
    assert T.safe_eval("980 * (1 + 19 / 100)", {}, ERLAUBT) == D("1166.2") and isinstance(T.safe_eval("980 * 2", {}, ERLAUBT), Decimal)
    assert T.safe_eval("gesamt * 2 - 1", {"gesamt": D("2.5")}, ERLAUBT) == D("4.0")
    assert T.safe_eval("-980 + 100", {}, ERLAUBT) == D(-880)
    with pytest.raises(ValueError, match="Division durch null"):
        T.safe_eval("980 / (100 - 100)", {}, ERLAUBT)


def test_die_zahlen_der_anfrage_bleiben_pflicht_ausser_ohne_strict():
    with pytest.raises(ValueError, match="steht nicht in der Anfrage"):
        T.safe_eval("980 * 777", {}, ERLAUBT)
    assert T.safe_eval("980 * 777", {}, ERLAUBT, strict=False) == D(980 * 777)
    assert T.safe_eval("max(980, 100)", {}, ERLAUBT) == D(980) and T.safe_eval("min(980, 100)", {}, ERLAUBT) == D(100)
