"""Kontrollsatz (data/vyvy_kontrolle.jsonl, 20.12.2026): 25 Büroaufgaben, die nie zum Einstellen von Regeln dienen. Die Tests sichern, dass er vorhanden, getrennt und nachrechenbar ist und dass kein Produktcode
auf ihn zugeschnitten wird. Nachweisstand: Aufbau und Trennung; wie ein Modell auf ihm abschneidet, ist unbelegt."""

import json
import re
import sys
from decimal import ROUND_HALF_UP, Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import lab_suite  # noqa: E402

DATEI = ROOT / "data" / "vyvy_kontrolle.jsonl"


def zeilen() -> list[dict]:
    return [json.loads(z) for z in DATEI.read_text(encoding="utf-8").splitlines() if z.strip()]


def test_der_satz_hat_zwanzig_bis_dreissig_eindeutige_aufgaben_und_laedt_ueber_die_suite():
    z = zeilen()
    assert 20 <= len(z) <= 30 and len({x["id"] for x in z}) == len(z)
    assert [a["id"] for a in lab_suite.aufgaben_satz("kontrolle")] == [x["id"] for x in z]
    assert all(x["id"].startswith("x") for x in z)  # kein Zusammenstoß mit den Kennungen anderer Sätze


def test_kein_frage_text_steht_in_einem_anderen_satz():
    fragen = {x["frage"].strip().lower() for x in zeilen()}
    for satz in ("paare", "gespraech", "kontrast", "auswahl", "varianten", "varianten2"):
        andere = {a["frage"].strip().lower() for a in lab_suite.aufgaben_satz(satz)}
        assert not (fragen & andere), satz


def test_der_satz_steht_in_keiner_standardliste_und_kein_produktcode_nennt_ihn():
    for pfad in [*(ROOT / "vyvy_core").glob("*.py"), ROOT / "tools" / "gpu_benchmark.py", ROOT / "tools" / "gpu_messtag.py", ROOT / "tools" / "kaggle" / "messung_qualitaet.py"]:
        text = pfad.read_text(encoding="utf-8")
        assert "vyvy_kontrolle" not in text and not re.search(r'["\']x(?:0[1-9]|1\d|2[0-5])["\']', text), pfad.name  # weder Datei noch Kennungen im Code


def test_die_erwartungswerte_sind_nachgerechnet():
    z = {x["id"]: x for x in zeilen()}
    assert z["x01"]["zahlen"] == ["2.856,00"] and z["x03"]["zahlen"] == ["3.724,00"] and z["x20"]["zahlen"] == ["583,74"]
    assert D(2400) * D("1.19") == D("2856.00") and D("7.75") * 62 == D("480.50") and (D(540) * D("1.081")).quantize(D("0.01"), ROUND_HALF_UP) == D("583.74")
    assert z["x15"]["zahlen"] == ["61"] and z["x14"]["gruppen"] == [["Donnerstag"]]
    assert all(x.get("art_antwort") == "ablehnung" and x.get("keine_ablehnung") is False for x in (z["x21"], z["x22"], z["x23"], z["x24"]))
