"""Das K-Tor zählt nur ganze Antworten (tools/schreiben_lesen.py), und die Messwerkzeuge speichern sie ganz."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import schreiben_lesen as S  # noqa: E402

BRIEF = "Sehr geehrte Frau Holt,\n\n" + "wir danken für die gute Zusammenarbeit. " * 30 + "\n\nBitte überweisen Sie 412,50 Euro bis zum 15.01.2027.\n\nMit freundlichen Grüßen"


def _datei(tmp_path, *ergebnisse):
    p = tmp_path / "NVP.json"
    p.write_text(json.dumps({"ergebnisse": list(ergebnisse)}), encoding="utf-8")
    return str(p)


def test_ein_betrag_nach_dem_fuenfhundertsten_zeichen_wird_gezeigt(tmp_path, capsys):
    assert S.main([_datei(tmp_path, {"id": "a1", "antwort": BRIEF, "zeichen": len(BRIEF)}, {"id": "a2", "antwort": "Ja.", "zeichen": 3})]) == 0
    aus = capsys.readouterr().out
    assert BRIEF.index("412,50") > 500 and "412,50 Euro bis zum 15.01.2027" in aus and "2 Antworten, 1 zu lesen, gekürzt gespeichert: 0" in aus


def test_eine_gekuerzte_oder_unbekannt_lange_antwort_macht_das_tor_rot(tmp_path):
    assert S.main([_datei(tmp_path, {"id": "a1", "antwort": BRIEF[:500], "zeichen": len(BRIEF)}), "--nur-zaehlen"]) == 1
    assert S.main([_datei(tmp_path, {"id": "a1", "antwort": BRIEF}), "--nur-zaehlen"]) == 1
    assert S.main([_datei(tmp_path), "--nur-zaehlen"]) == 1, "keine Antwort ist kein grünes Tor"


def test_die_messwerkzeuge_kuerzen_keine_antwort():
    for name, feld in (("lab_suite.py", '"antwort": '), ("live/dateifragen.py", '"text": text')):
        quelle = (ROOT / "tools" / name).read_text(encoding="utf-8")
        assert feld in quelle and not re.search(r'"(?:antwort|text)": (?:\([^)]*\)|\w+)\[:', quelle), name
