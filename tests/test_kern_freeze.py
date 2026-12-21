"""Kern-Freeze (Eigentümer 21.12.2026, Stand 0ef0081c): vyvy_core/kern.py und vyvy_core/tools.py ändern sich nur bei einem reproduzierbaren, allgemeinen Fehler aus dem echten Betrieb, nicht mehr zum
Einstellen auf den 140 Entwicklungsfällen. Wer sie trotzdem ändert, trägt die neuen Prüfsummen und den Grund in core/kern_freeze.json ein: die Änderung wird dadurch im Diff sichtbar und begründet."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FREEZE = json.loads((ROOT / "core" / "kern_freeze.json").read_text(encoding="utf-8"))


def _sha(pfad: str) -> str:
    return hashlib.sha256((ROOT / pfad).read_bytes()).hexdigest()


def test_kern_und_werkzeuge_entsprechen_dem_eingefrorenen_stand():
    for pfad, sha in FREEZE["dateien"].items():
        assert _sha(pfad) == sha, f"{pfad} weicht vom eingefrorenen Stand ab. Nur bei einem reproduzierbaren, allgemeinen Fehler aus dem Betrieb ändern; dann core/kern_freeze.json mit neuer Prüfsumme und Grund fortschreiben."


def test_der_freeze_nennt_stand_regel_und_den_grund_jeder_aenderung():
    assert FREEZE["stand_commit"] == "0ef0081c" and "reproduzierbar" in FREEZE["regel"]
    assert isinstance(FREEZE["aenderungen"], list)
    assert set(FREEZE["dateien"]) == {"vyvy_core/kern.py", "vyvy_core/tools.py"}
