"""Die Vollklasse-Kandidaten auf zwei T4 (Kaggle), in Q4 wie auf einem Büro-Server: 24 Kurz-Karten, 20 Sparring-Fälle, 16 Aktionsbitten und 10 freie Aufgaben. Nur erfundene Daten, Gewichte bleiben in der Sitzung.

Von Hand, privates Notebook, Internet an, Accelerator GPU T4 x2:

    !git clone -q https://github.com/theosmi33-droid/vyvy-ai /kaggle/working/repo && git -C /kaggle/working/repo fetch -q origin lokal/aios-vollklasse && git -C /kaggle/working/repo checkout -q <COMMIT>
    !python /kaggle/working/repo/tools/kaggle/vollklasse_gpu.py --commit <COMMIT>

Einzelne Teile gehen mit --teile (karten, sparring, praxis), etwa --teile praxis.

Ergebnis: /kaggle/working/ergebnis/*.json mit allen Antworten; bewertet wird von Hand. Zeiten dieser Karten sind nicht die eines bestimmten Büro-Servers.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "kaggle"), str(ROOT / "tools" / "live")]


def lauf(befehl: list[str]) -> None:
    subprocess.run(befehl, check=True)


def einrichten(arbeit: Path) -> Path:
    """Bibliotheken, Texterkennung und das Embedding-Modell der Ordnersuche wie im Prüflauf auf GitHub."""
    pins = [z.strip() for z in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if "==" in z and z.split("==")[0].strip() not in ("llama-cpp-python", "huggingface_hub")]
    lauf([sys.executable, "-m", "pip", "install", "--quiet", *pins])
    lauf(["bash", "-c", "apt-get update -qq && apt-get install -y -qq tesseract-ocr tesseract-ocr-deu >/dev/null"])
    umwandeln = str(arbeit / "umwandeln" / "bin" / "python")
    # Auf Kaggle scheitert ensurepip: die Umgebung entsteht ohne pip, pip kommt von außen hinein.
    lauf([sys.executable, "-m", "venv", "--clear", "--without-pip", str(arbeit / "umwandeln")])
    lauf([sys.executable, "-m", "pip", "--python", umwandeln, "install", "--quiet", "pip"])
    lauf([umwandeln, str(ROOT / "tools" / "live" / "ordner_einbetter.py"), "bauen", "--out", str(arbeit / "einbetter")])
    return arbeit / "einbetter" / "granite-embedding-97m-multilingual-r2-Q8_0.gguf"


def main(argv: list[str] | None = None) -> int:
    import messung_qualitaet as M

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--commit", required=True)
    ap.add_argument("--modelle", default="qwen3.6-35b-a3b,gemma-4-26b-a4b,qwen3.8-27b")
    ap.add_argument("--teile", default="karten,sparring,praxis")
    ap.add_argument("--arbeit", type=Path, default=Path("/kaggle/working"))
    a = ap.parse_args(argv)
    gewollt = a.teile.split(",")
    if set(gewollt) - {"karten", "sparring", "praxis"}:
        raise SystemExit("--teile kennt nur karten, sparring und praxis")
    M.pruefe_commit(a.commit)
    karten = M.gpus()
    if not karten:
        raise SystemExit("Keine GPU gefunden: im Notebook den Accelerator auf GPU T4 x2 stellen")
    import vollklasse as V

    aus = a.arbeit / "ergebnis"
    aus.mkdir(parents=True, exist_ok=True)
    server = M.schritt_bauen(SimpleNamespace(), a.arbeit, M.cuda_architektur(karten))
    os.environ["VYVY_SERVER_BIN"] = str(server)
    try:
        einbetter = einrichten(a.arbeit)
    except subprocess.CalledProcessError as e:  # ohne Embedding-Modell entfällt nur der Dienstteil
        print(f"Dienstteil entfällt: {e}", flush=True)
        einbetter = None
    if einbetter is None and gewollt == ["praxis"]:
        return 1  # nichts zu messen: keine Modelle laden
    for kennung in a.modelle.split(","):
        m = V.kandidat(kennung)["gpu"]
        ordner = M.waehle_ordner([Path("/tmp/modelle"), a.arbeit / "modelle"], m["bytes"])
        lauf([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ordner),
              "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"])
        datei = next(ordner.rglob(m["datei"]))
        os.environ["VYVY_MODELL_ORDNER"] = str(datei.parent)
        teile = [["lauf", "--teil", t, "--datei", str(datei), "--server", str(server)] for t in ("karten", "sparring") if t in gewollt] + ([["praxis", "--einbetter", str(einbetter)]] if einbetter and "praxis" in gewollt else [])
        for teil in teile:
            name = teil[2] if teil[0] == "lauf" else "praxis"
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "live" / "vollklasse.py"), *teil, "--modell", kennung, "--geraet", "gpu", "--out", str(aus / f"{kennung}-{name}.json")])
            print("ERGEBNIS " + json.dumps({"modell": kennung, "teil": name, "rueckgabe": r.returncode}), flush=True)
        datei.unlink()
    return 1 if "praxis" in gewollt and einbetter is None else 0


if __name__ == "__main__":
    raise SystemExit(main())
