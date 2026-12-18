"""Der Trainingsbestand des Vyvy-Adapters: nur, was der echte Kern ohne Korrektur annimmt; Mengen nach Vorlage getrennt; keine Überlappung mit den Entwicklungssätzen."""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_vyvy_train as B  # noqa: E402


def test_jede_familie_wird_vom_echten_kern_angenommen(tmp_path):
    for familie, fabrik, varianten, _ in B.FAMILIEN:
        for v in range(varianten):
            r = random.Random(f"t|{familie}|{v}")
            vorgang = fabrik(v)(r)
            beispiele, grund = B.spiele(vorgang)
            assert not grund, (familie, v, grund)
            assert beispiele and all(b["messages"][-1]["role"] == "assistant" and b["messages"][0]["role"] == "system" for b in beispiele)
            for b in beispiele:
                json.loads(b["messages"][-1]["content"])  # jeder Zielschritt ist ein Schritt im Format des Kerns


def test_mengen_sind_nach_vorlage_getrennt_und_stabil():
    zuordnung = {(f, v): B.menge(f, v) for f, _, n, _ in B.FAMILIEN for v in range(n)}
    assert {"train", "val", "test"} <= set(zuordnung.values())
    assert zuordnung == {(f, v): B.menge(f, v) for f, _, n, _ in B.FAMILIEN for v in range(n)}


def test_die_sollzahl_prueft_ganze_betraege_ohne_nachkommanullen():
    assert B._steht("660,00", "Ein Monitor kostet brutto 660 Euro.") and not B._steht("66,00", "kostet 660 Euro") and B._steht("1.250,50", "sind 1.250,50 Euro")


def test_gramme_der_entwicklungssaetze_werden_erkannt():
    fremd = B.fremde_saetze()
    assert fremd and B.gramme("Position 1: 4 Stück zu 120 Euro, Position 2: 12 Stück zu 35 Euro") & fremd
    assert not B.gramme("Die Rechnung von Kanzlei Sommer lautet auf 1.200 Euro netto") & fremd
