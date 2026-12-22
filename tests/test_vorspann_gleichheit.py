"""Eingrenzung abweichender Antworten mit und ohne Vorspann (tools/benchmark/vorspann_gleichheit.py): der Vergleich zweier Antworten Token für Token. Nachweisstand: Attrappe; der Befund entsteht am echten Modell."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "benchmark"))

import vorspann_gleichheit as V  # noqa: E402


def lauf(*token):
    return {"token": [t for t, _ in token], "werte": [w for _, w in token]}


def test_gleiche_antworten_und_gleiche_werte_sind_bitgleich():
    a = lauf(("Gern", {"Gern": -0.1, "Ja": -2.4}), ("!", {"!": -0.2}))
    assert V.vergleich(a, a) == {"gleiche_token": 2, "von": 2, "erster_wert_max": 0.0, "wert_max_bis_zur_abweichung": 0.0, "abstand_an_der_abweichung": None}


def test_die_erste_abweichung_nennt_den_abstand_der_beiden_kandidaten():
    a = lauf(("Gern", {"Gern": -0.10, "Ja": -2.4}), ("ich", {"ich": -0.70, "wir": -0.71}), ("x", {"x": 0.0}))
    b = lauf(("Gern", {"Gern": -0.12, "Ja": -2.3}), ("wir", {"wir": -0.69, "ich": -0.72}), ("y", {"y": 0.0}))
    r = V.vergleich(a, b)
    assert (r["gleiche_token"], r["von"]) == (1, 3) and r["erster_wert_max"] == 0.1 and r["abstand_an_der_abweichung"] == 0.01


def test_der_gemeinsame_anfang_zweier_eingaben():
    assert V.gemeinsam([1, 2, 3, 4], [1, 2, 9]) == 2 and V.gemeinsam([], [1]) == 0
