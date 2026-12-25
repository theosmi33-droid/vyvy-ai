"""GPU-Gegenmessung zum Prüfstand (Eigentümer 25.12.2026): Tempo und Spitze des Grafikspeichers für die Vergleichsbasis und einen Herausforderer, dieselben 47 bekannten Aufgaben durch den echten Dienst.

    !git clone -q https://github.com/theosmi33-droid/vyvy-ai /kaggle/working/repo && git -C /kaggle/working/repo fetch -q origin <ZWEIG> && git -C /kaggle/working/repo checkout -q <COMMIT>
    !python /kaggle/working/repo/tools/kaggle/pruefstand_gpu.py --commit <COMMIT> --motoren basis,gemma-4-12b-qat

Notebook: privat, Internet an, Accelerator GPU T4 x2; genutzt wird nur Karte 0. Serverzeile wie auf dem Produkt: 2 Plätze zu 8192 Token, Nachdenken aus. Bewertet wird hier nichts; die Antworten liest der Prüfstand
auf der CPU. Ausgegeben werden nur Zahlen. Zeiten dieser Karte gelten nicht für die Zielhardware."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "kaggle")]
BETRIEB = Path("/tmp/vyvy-pruefstand-gpu")
PORT = 8080


def modell_des_motors(motor: str) -> dict:
    """Aus dem Register selbst gelesen: Dieses Programm läuft mit dem Python des Notebooks, dem die Bibliotheken des Prüfstands fehlen (Version 20: „No module named 'pruefstand'“)."""
    p = json.loads((ROOT / "core" / "model_registry.json").read_text(encoding="utf-8"))["pruefstand"]
    if motor == "basis":
        return p["basis"]["modell"]
    return next(h["modell"] for h in p["herausforderer"] if h["modell"]["pack"] == motor)


def vram_mib() -> int:
    return int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-i", "0"], capture_output=True, text=True, check=True).stdout.split()[0])


def zahlen(datei: Path, spitze: int, leer: int) -> dict:
    """Nur Zahlen aus dem Ergebnis eines Laufs: Sekunden je Art, Token je Sekunde, Grafikspeicher."""
    d = json.loads(datei.read_text(encoding="utf-8"))
    t = [a["antwort"].get("timings") or {} for a in d["aufnahmen"]]
    rate = lambda n, ms, mindestens: round(statistics.median(w), 1) if (w := [x[n] / x[ms] * 1000 for x in t if x.get(n, 0) > mindestens and x.get(ms)]) else None  # noqa: E731
    sekunden = {a: [r["sekunden"] for r in d["aufgaben"] if r["art"] == a] for a in ("fundstelle", "mail")}
    return {"modell": d["lauf"]["modell"], "aufgaben": len(d["aufgaben"]), "median_s": {a: round(statistics.median(v), 1) for a, v in sekunden.items() if v}, "laengste_s": max(r["sekunden"] for r in d["aufgaben"]),
            "schreiben_token_je_s": rate("predicted_n", "predicted_ms", 20), "lesen_token_je_s": rate("prompt_n", "prompt_ms", 200), "grafikspeicher_spitze_mib": spitze, "davon_vorher_belegt_mib": leer}


def messe(py: str, motor: str, server: Path, plan: dict, aus: Path) -> dict:
    import denkmodus
    import messung_qualitaet as M

    m = modell_des_motors(motor)
    ordner = M.waehle_ordner([Path("/tmp/modelle"), aus / "modelle"], m["bytes"])
    subprocess.run([py, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ordner), "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"], check=True)
    datei = next(ordner.rglob(m["datei"]))
    leer, spitze, fertig = vram_mib(), [0], threading.Event()

    def messen() -> None:
        while not fertig.wait(1.0):
            spitze[0] = max(spitze[0], vram_mib())

    umgebung = {**os.environ, "CUDA_VISIBLE_DEVICES": "0"}
    faden = threading.Thread(target=messen, daemon=True)
    faden.start()
    with (BETRIEB / f"server-{motor}.log").open("wb") as log:
        p = subprocess.Popen(denkmodus.server_befehl(plan, str(server), datei, PORT, 0), stdout=log, stderr=subprocess.STDOUT, env=umgebung, cwd=BETRIEB, start_new_session=True)
        try:
            denkmodus.warte(f"http://127.0.0.1:{PORT}/health", p, 1200)
            ergebnis = aus / f"gpu-{motor}.json"
            subprocess.run([py, str(ROOT / "tools" / "live" / "pruefstand.py"), "qualifizierung", "--motor", motor, "--vor-freigabe", "GPU-Gegenmessung", "--modell-url", f"http://127.0.0.1:{PORT}", "--slot-ordner", str(BETRIEB / "slots"),
                            "--geraet", "GPU", "--out", str(ergebnis)], check=True, cwd=ROOT, env=umgebung)
        finally:
            p.terminate()
            p.wait(60)
            fertig.set()
            faden.join()
            datei.unlink(missing_ok=True)  # Platz für das nächste Modell
    return zahlen(ergebnis, spitze[0], leer)


def main(argv: list[str] | None = None) -> int:
    import messung_qualitaet as M
    from blackbox import OCR, texterkennung

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--commit", required=True)
    ap.add_argument("--motoren", default="basis", help="durch Komma getrennt, aus core/model_registry.json (pruefstand)")
    ap.add_argument("--arbeit", type=Path, default=Path("/kaggle/working"))
    a = ap.parse_args(argv)
    M.pruefe_commit(a.commit)
    plan = {**M.lade_plan(), "slots": 2, "kontext_je_slot": 8192}
    wahl = SimpleNamespace(commit=a.commit, modell="qwen35-9b", arch="", trotzdem=False)
    info = M.schritt_umgebung(wahl, a.arbeit)
    py = M.python_312(a.arbeit, OCR)
    texterkennung(py)
    server = M.schritt_bauen(wahl, a.arbeit, info["arch"])
    (BETRIEB / "slots").mkdir(parents=True, exist_ok=True, mode=0o700)
    aus = a.arbeit / "pruefstand-gpu"
    aus.mkdir(parents=True, exist_ok=True)
    alle = {}
    for motor in a.motoren.split(","):
        try:
            alle[motor] = messe(py, motor, server, plan, aus)
        except Exception as e:  # noqa: BLE001 - ein Modell, das nicht lädt, hält das andere nicht auf
            alle[motor] = {"fehler": f"{type(e).__name__}: {str(e)[:200]}"}
        print(motor, json.dumps(alle[motor], ensure_ascii=False), flush=True)
        (aus / "zahlen.json").write_text(json.dumps(alle, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ERGEBNIS " + json.dumps(alle, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
