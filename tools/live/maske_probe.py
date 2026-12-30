"""Wovon hängt die Startzeit der Zusatz-Maske ab? Misst Sitzungs-Einstellungen von onnxruntime mit kaltem Dateicache (nur im Prüflauf, mit sudo): Laden, erste Unterlage, je weitere, Speicherspitze
und ob die Funde dieselben sind.

    PY_DER_MASKE tools/live/maske_probe.py MODELLORDNER"""

from __future__ import annotations

import hashlib
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
ROOT = HIER.parents[1]
sys.path[:0] = [str(ROOT), str(HIER)]

VARIANTEN = {
    "wie heute": {},
    "ohne Vorpacken": {"eintraege": {"session.disable_prepacking": "1"}},
    "ohne Graph-Optimierung": {"optimierung": "ORT_DISABLE_ALL"},
    "nur einfache Optimierung": {"optimierung": "ORT_ENABLE_BASIC"},
    "ohne Vorpacken, einfache Optimierung": {"eintraege": {"session.disable_prepacking": "1"}, "optimierung": "ORT_ENABLE_BASIC"},
}


def kind(ordner: str, variante: str) -> None:
    t0 = time.monotonic()
    import numpy  # noqa: F401
    import onnxruntime as ort
    import pii_faelle as F

    from vyvy_core import maske as M

    t_import = time.monotonic() - t0
    einstellung, original = VARIANTEN[variante], ort.SessionOptions

    def optionen():
        o = original()
        for k, v in einstellung.get("eintraege", {}).items():
            o.add_session_config_entry(k, v)
        if "optimierung" in einstellung:
            o.graph_optimization_level = getattr(ort.GraphOptimizationLevel, einstellung["optimierung"])
        return o

    ort.SessionOptions = optionen
    docs = [[z.translate(str.maketrans("ćśźłđń", "cszldn")) for z in d["zeilen"]] for d in F.satz("pruefung", 3)]
    t = time.monotonic()
    modell = M.Gliner(Path(ordner), M.MODELLDATEI, 4)
    t_laden = time.monotonic() - t
    aus, zeiten = [], []
    for zeilen in docs:
        t = time.monotonic()
        aus.append(M.maskiere_zeilen(modell.finde, zeilen)[0])
        zeiten.append(time.monotonic() - t)
    spitze = next((int(z.split()[1]) // 1024 for z in Path("/proc/self/status").read_text().splitlines() if z.startswith("VmHWM")), None)
    print(json.dumps({"import_s": round(t_import, 2), "laden_s": round(t_laden, 2), "erste_s": round(zeiten[0], 2), "je_median_s": round(statistics.median(zeiten[1:]), 3), "spitze_mib": spitze,
                      "funde": hashlib.sha256(json.dumps(aus).encode()).hexdigest()[:12]}))


def main() -> int:
    if len(sys.argv) == 3:
        kind(sys.argv[1], sys.argv[2])
        return 0
    for variante in VARIANTEN:
        for lauf in (1, 2, 3):
            subprocess.run("sync && echo 3 | sudo tee /proc/sys/vm/drop_caches > /dev/null", shell=True, check=True)
            t = time.monotonic()
            aus = subprocess.run([sys.executable, __file__, sys.argv[1], variante], capture_output=True, text=True)
            gesamt = round(time.monotonic() - t, 2)
            print(json.dumps({"variante": variante, "lauf": lauf, "gesamt_s": gesamt}, ensure_ascii=False), (aus.stdout or aus.stderr[-800:]).strip(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
