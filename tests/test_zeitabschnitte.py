"""Zeitabschnitte je Antwort (tools/live/zeitabschnitte.py). Nachweisstand: Protokollzeilen des Modellservers aus dem Lauf 51034481291, kein Modell."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "live")]
import zeitabschnitte as Z  # noqa: E402

PROTOKOLL = """10.43.216.485 I slot launch_slot_: id  0 | task 175 | processing task, is_child = 0
10.50.000.001 I slot print_timing: id  0 | task 175 | prompt processing, n_tokens =    256, progress = 0.17, t =   5.49 s / 46.60 tokens per second
"""
ZEILEN = """10.43.216.485 I slot launch_slot_: id  0 | task 175 | processing task, is_child = 0
10.58.021.511 I slot print_timing: id  0 | task 175 | prompt eval time =    3618.32 ms /    35 tokens (  103.38 ms per token,     9.67 tokens per second)
10.58.021.520 I slot print_timing: id  0 | task 175 |        eval time =   11186.66 ms /    47 tokens (  243.19 ms per token,     4.11 tokens per second)
10.58.021.746 I slot      release: id  0 | task 175 | stop processing: n_tokens = 2583, truncated = 0
10.58.034.818 I slot launch_slot_: id  0 | task 224 | processing task, is_child = 0
11.28.194.659 I slot print_timing: id  0 | task 224 | prompt eval time =   23524.54 ms /   282 tokens (   83.42 ms per token,    11.99 tokens per second)
11.28.194.718 I slot print_timing: id  0 | task 224 |        eval time =    6635.26 ms /    28 tokens (  245.75 ms per token,     4.07 tokens per second)
11.28.195.371 I slot      release: id  0 | task 224 | stop processing: n_tokens = 2842, truncated = 0
"""




def test_aufrufe_nennen_lesen_und_schreiben_getrennt():
    a = Z.aufrufe(ZEILEN)
    assert [(x["gelesen"], x["geschrieben"]) for x in a] == [(35, 47), (282, 28)]
    assert a[1]["lesen_s"] == 23.52 and a[1]["schreiben_s"] == 6.64 and a[1]["dauer_s"] == pytest.approx(30.16, abs=0.01)


def test_ein_aufruf_ohne_ende_oder_ohne_anfang_zaehlt_nicht():
    assert Z.aufrufe(PROTOKOLL) == []
    assert len(Z.aufrufe("\n".join(ZEILEN.splitlines()[1:]))) == 1


def test_die_letzte_fassung_steht_getrennt_von_den_frueheren():
    z = Z.zerlege(50.0, Z.aufrufe(ZEILEN))
    assert (z["lesen_s"], z["schreiben_letzte_s"], z["schreiben_davor_s"], z["rest_s"], z["aufrufe"]) == (27.1, 6.6, 11.2, 5.0, 2)
    assert Z.zerlege(0.5, []) == {"lesen_s": 0, "schreiben_letzte_s": 0.0, "schreiben_davor_s": 0, "rest_s": 0.5, "aufrufe": 0, "gelesen": 0, "geschrieben": 0}


def test_die_drosselung_naehert_sich_dem_ziel_und_gibt_nie_mehr_als_die_ganze_maschine(monkeypatch):
    stand = {"quote": 400.0}
    monkeypatch.setattr(Z, "tempo", lambda: {"lesen_tok_s": 14.0, "schreiben_tok_s": min(5.4, stand["quote"] / 70)})
    monkeypatch.setattr(Z.subprocess, "run", lambda argv, check: stand.update(quote=float(argv[6].split("=")[1].rstrip("%"))))
    e = Z.drosseln("mini-n150", "x.scope", 400.0)
    assert e["passt"] and abs(e["erreicht"]["schreiben_tok_s"] - 2.7) < 0.15 and e["verlauf"][0]["quote"] is None
    monkeypatch.setattr(Z, "tempo", lambda: {"lesen_tok_s": 14.0, "schreiben_tok_s": 2.0})
    zu_langsam = Z.drosseln("buero-gebraucht", "x.scope", 400.0)
    assert not zu_langsam["passt"] and len(zu_langsam["verlauf"]) == 1


def test_der_bericht_nennt_anteile_und_antworten_ohne_modell():
    r = {"id": "a-1", "arten": ["pdf"], "http": 200, "sekunden": 50.0, "erstes_s": 0.5, "karte_s": 1.0, "hintergrund_s": 20.0, **Z.zerlege(50.0, Z.aufrufe(ZEILEN))}
    t = Z.bericht("x", [r, {**r, "arten": [], "sekunden": 0.5, "erstes_s": None, **Z.zerlege(0.5, [])}])
    assert "Einlesen 54 %" in t and "2 Fragen, 1 davon mit Modell" in t and "bis 10 s 2 von 2" in t
