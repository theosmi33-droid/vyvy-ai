"""Werkzeug der Vorab-Messung zur Ordnersuche: an eigenen Zwei-Zeilen-Beispielen, nicht an den Messsätzen."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import ordnersuche_vorab as O  # noqa: E402


def test_gefunden_verfehlt_und_ursache():
    dokumente = {"a": ["a.pdf\tDer Hofschlüssel liegt am Empfang."], "b": ["b.pdf\tDie Gartenpflege beginnt im Mai."]}
    e = O.messe(dokumente, [{"fall": "a", "frage": "Wo liegt der Hofschlüssel?", "noetig": ["Der Hofschlüssel liegt am Empfang."]}, {"fall": "b", "frage": "Wann wird gemäht?", "noetig": ["Die Gartenpflege beginnt im Mai."]}], None)
    z = e[("wort", 7_000)]
    assert (z["aufgaben"], z["gefunden"], z["kein gemeinsames Wort (Synonym, Umschreibung)"]) == (2, 1, 1)
    assert O.ursache("Wie hoch ist die Miete?", "Monatsmieten werden vorab gezahlt.") == "nur Wortteil gleich (Zusammensetzung, Beugung)"


def test_abschnitte_bleiben_in_ihrer_datei_und_die_grenze_gilt():
    teile = O.abschnitte([("x", "eins " * 100), ("x", "zwei " * 100), ("y", "drei")])
    assert [a["datei"] for a in teile] == ["x", "x", "y"]
    assert len(O.auswahl(O.index(teile, "unicode61"), teile, "eins zwei", "wort", 600)) == 1


def test_der_gezielte_satz_ist_in_sich_schluessig():
    faelle = json.loads((O.PRUEFSTAND / "ordnersuche_gezielt.json").read_text(encoding="utf-8"))["faelle"]
    assert len({f["id"] for f in faelle}) == len(faelle) == 32
    assert all(f["noetig"] in f["zeilen"] and f["art"] in ("zusammensetzung", "synonym") for f in faelle)


def test_der_ganze_lauf_schreibt_bericht_und_datei(tmp_path, monkeypatch, capsys):
    dokumente = {"a": ["a.pdf\tDer Hofschlüssel liegt am Empfang."]}
    monkeypatch.setattr(O, "satz_vorhanden", lambda: (dokumente, [{"fall": "a", "frage": "Wo liegt der Hofschlüssel?", "noetig": ["Der Hofschlüssel liegt am Empfang."]}], 0))
    assert O.main(["--out", str(tmp_path / "e.json")]) == 0
    assert "| wort | 7000 |" in capsys.readouterr().out
    assert json.loads((tmp_path / "e.json").read_text(encoding="utf-8"))["gewertet"] == 1
