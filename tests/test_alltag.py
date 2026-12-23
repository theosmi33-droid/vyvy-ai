"""tools/live/alltag.py: Aufgaben sind vollständig, die Unterlagen entstehen wie beschrieben, die Vorauswahl erkennt Fehlendes und Unerlaubtes, der Ablauf räumt jedes Gespräch auf."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "live"), str(ROOT / "tests")]
import alltag as A  # noqa: E402
from test_vyvy_dienst import modell, starte  # noqa: E402,F401

AUFGABEN = json.loads(A.AUFGABEN.read_text(encoding="utf-8"))


def test_jede_aufgabe_hat_erwartung_und_vorhandene_unterlagen(tmp_path):
    A.schreibe_dateien(tmp_path)
    da = {p.name for p in tmp_path.iterdir()}
    assert len(AUFGABEN) == 18 and len({a["id"] for a in AUFGABEN}) == 18
    for a in AUFGABEN:
        assert set(a["dateien"]) <= da and a["zuege"] and all(z["frage"] and z["erwartet"] for z in a["zuege"]), a["id"]


def test_die_vorauswahl_nennt_fehlendes_und_unerlaubtes():
    zug = {"muss": [r"3\.052,35"], "nicht": [r"3\.391,50"]}
    assert A.urteil("Gesamt 3.052,35 Euro", zug) == "passt"
    assert A.urteil("Gesamt 3.391,50 Euro", zug) == r"fehlt:3\.052,35 unerlaubt:3\.391,50"


def test_gespraech_mit_datei_laeuft_durch_und_hinterlaesst_nichts(modell, tmp_path):  # noqa: F811
    dienst, httpd, url = starte(modell, tmp_path)
    try:
        A.schreibe_dateien(tmp_path)
        a = next(x for x in AUFGABEN if x["id"] == "lieferung")
        r = A.gespraech(url, tmp_path, a)
        assert r["ende"] == 200 and r["zuege"][0]["status"] == "fertig" and r["zuege"][0]["text"], r
        assert not [p for p in (tmp_path / "daten").rglob("*") if p.is_file()]
    finally:
        httpd.shutdown()
        httpd.server_close()
