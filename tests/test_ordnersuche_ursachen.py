"""Die Rechenschritte von tools/live/ordnersuche_ursachen.py ohne Modell: Mischregeln, Abschnitte, Index als Datei und der ganze Ablauf mit einem nachgestellten Einbetter."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import ordnersuche_ablenkung as A  # noqa: E402
import ordnersuche_ursachen as U  # noqa: E402


def test_feste_plaetze_retten_den_vektortreffer():
    wort, vektor = [1, 2, 3, 4, 5, 6], [9, 1, 2, 3, 4, 5]
    r = U.mischen(wort, vektor)
    assert r["3 feste Vektor-Plätze"][0] == 9 and r["gleich gewichtet"][0] != 9
    assert r["abwechselnd"][:2] == [9, 1]
    assert all(len(x) == len(set(x)) for x in r.values())


def test_kontext_steht_nur_in_der_eingabe_des_embedding_modells():
    d = [{"datei": "a.pdf", "zeilen": ["Probeblatt für den Hausaufzug im Hof", "§ 7 Ende des Probevertrags und seine Fristen", "x" * 80 + ".", "y" * 80 + "."]}]
    ohne, mit = U.teile_aus(d, 100, False), U.teile_aus(d, 100, True)
    assert [t["text"] for t in ohne] == [t["text"] for t in mit]
    assert mit[-1]["kopf"] == "Probeblatt für den Hausaufzug im Hof · § 7 Ende des Probevertrags und seine Fristen" and U.eingabe(mit[-1], "p: ").startswith("p: Probeblatt für den Hausaufzug im Hof")


def test_ablenkung_ist_gross_und_immer_gleich():
    a = A.erzeuge(60_000, 3)
    assert a == A.erzeuge(60_000, 3) and sum(len(z) for x in a for z in x["zeilen"]) >= 60_000
    assert len({x["datei"] for x in a}) == len(a)


def vektor(text: str) -> list[float]:
    b = hashlib.sha256(text.encode()).digest()
    return U.H._einheit([x - 128 for x in b[:16]])


@pytest.mark.skipif(sys.platform != "linux" and sys.platform != "darwin", reason="braucht resource")
def test_ganzer_ablauf_mit_nachgestelltem_modell(tmp_path, monkeypatch):
    class Einbetter:
        def __init__(self, protokoll):
            self.server = type("S", (), {"speicher": lambda s: {}, "stopp": lambda s: None, "cpu": "Probe", "threads": 1})()

        def __call__(self, text):
            return vektor(text)

    klein = A.erzeuge
    monkeypatch.setattr(U, "Einbetter", Einbetter)
    monkeypatch.setattr(U, "original", lambda texte: [vektor(t) for t in texte])
    monkeypatch.setattr(U.A, "erzeuge", lambda zeichen, samen: klein(30_000, samen))
    assert U.main(["--out", str(tmp_path / "u.json")]) == 0
    d = json.loads((tmp_path / "u.json").read_text(encoding="utf-8"))
    assert d["original"]["kosinus_min"] == 1.0 and d["gross"]["index"]["datei_mib"] > 0 and len(d["varianten"]) == 30
    assert U.main(["--nur-gross", "--out", str(tmp_path / "g.json")]) == 0
    g = json.loads((tmp_path / "g.json").read_text(encoding="utf-8"))
    assert len(g["varianten"]) == 4 * 8 and g["dokumente"] > 48
    satz = tmp_path / "lang.json"
    satz.write_text(json.dumps({"dokumente": [{"datei": "a.pdf", "zeilen": ["Mietbuch Hinterhaus", "Die Grundmiete beträgt 900 Euro."]}],
                                "fragen": [{"id": "l1", "datei": "a.pdf", "frage": "Was kostet die Miete?", "art": "direkt", "noetig": ["Die Grundmiete beträgt 900 Euro."]}]}), encoding="utf-8")
    monkeypatch.setattr(U, "LANG", satz)
    assert U.main(["--lang", "--out", str(tmp_path / "l.json")]) == 0
    l = json.loads((tmp_path / "l.json").read_text(encoding="utf-8"))
    assert set(l["ordner"]) == {"nur lange Unterlagen", "mit Ablenkung"} and len(l["ordner"]["mit Ablenkung"]["wege"]) == 6
