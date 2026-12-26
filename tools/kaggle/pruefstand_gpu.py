"""GPU-Gegenmessung zum Prüfstand (Eigentümer 25.12.2026): Tempo und Spitze des Grafikspeichers für die Vergleichsbasis und einen Herausforderer, dieselben 47 bekannten Aufgaben durch den echten Dienst.

    !git clone -q https://github.com/theosmi33-droid/vyvy-ai /kaggle/working/repo && git -C /kaggle/working/repo fetch -q origin <ZWEIG> && git -C /kaggle/working/repo checkout -q <COMMIT>
    !python /kaggle/working/repo/tools/kaggle/pruefstand_gpu.py --commit <COMMIT> --motoren basis,gemma-4-12b-qat

Notebook: privat, Internet an, Accelerator GPU T4 x2; ohne --karten wird nur Karte 0 genutzt. Serverzeile wie auf dem Produkt: 2 Plätze zu 8192 Token, Nachdenken aus. Bewertet wird hier nichts; die Antworten liest der Prüfstand
auf der CPU. Ausgegeben werden nur Zahlen. Zeiten dieser Karte gelten nicht für die Zielhardware.

Versiegelter Satz (Auditor, 26.12.2026): Satz und Aufgabenliste kommen aus einem privaten Datensatz, die Prüfsummen werden vor dem Lauf verglichen, Antworten und Laufprotokoll stehen nur in der privaten Ausgabe.

    !python …/pruefstand_gpu.py --commit <COMMIT> --motoren gemma-4-12b-qat --satz /kaggle/input/<datensatz>/<satz>.json --aufgaben /kaggle/input/<datensatz>/aufgaben.json --sha-satz <sha256> --sha-aufgaben <sha256>"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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


def vram_mib(karten: str = "0") -> int:
    """Belegter Grafikspeicher, über alle benutzten Karten addiert."""
    return sum(map(int, subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-i", karten], capture_output=True, text=True, check=True).stdout.split()))


def zahlen(datei: Path, spitze: int, leer: int) -> dict:
    """Nur Zahlen aus dem Ergebnis eines Laufs: Sekunden je Art, Token je Sekunde, Grafikspeicher."""
    d = json.loads(datei.read_text(encoding="utf-8"))
    t = [a["antwort"].get("timings") or {} for a in d["aufnahmen"]]
    rate = lambda n, ms, mindestens: round(statistics.median(w), 1) if (w := [x[n] / x[ms] * 1000 for x in t if x.get(n, 0) > mindestens and x.get(ms)]) else None  # noqa: E731
    sekunden = {a: [r["sekunden"] for r in d["aufgaben"] if r["art"] == a] for a in ("fundstelle", "mail")}
    return {"modell": d["lauf"]["modell"], "aufgaben": len(d["aufgaben"]), "median_s": {a: round(statistics.median(v), 1) for a, v in sekunden.items() if v}, "laengste_s": max(r["sekunden"] for r in d["aufgaben"]),
            "schreiben_token_je_s": rate("predicted_n", "predicted_ms", 20), "lesen_token_je_s": rate("prompt_n", "prompt_ms", 200), "grafikspeicher_spitze_mib": spitze, "davon_vorher_belegt_mib": leer}


def versiegelt(satz: Path | None, aufgaben: Path | None, sha_satz: str, sha_aufgaben: str) -> list[str]:
    """Die Angaben für den Prüfstand; bricht vor dem Lauf ab, wenn eine Datei nicht die versiegelte ist. Ein verbrauchter Satz kommt nicht zurück."""
    if not (satz or aufgaben or sha_satz or sha_aufgaben):
        return []
    if not (satz and aufgaben and sha_satz and sha_aufgaben):
        raise SystemExit("Ein versiegelter Satz braucht --satz, --aufgaben, --sha-satz und --sha-aufgaben.")
    for name, datei, soll in (("Satz", satz, sha_satz), ("Aufgabenliste", aufgaben, sha_aufgaben)):
        if hashlib.sha256(datei.read_bytes()).hexdigest() != soll.lower():
            raise SystemExit(f"{name}: Prüfsumme stimmt nicht. Es wurde nichts gemessen.")
    return ["--satz", str(satz), "--aufgaben", str(aufgaben)]


def pruefstand(befehl: list[str], umgebung: dict, protokoll: Path | None) -> None:
    """Mit `protokoll` geht alles, was der Lauf schreibt, nur in diese Datei der privaten Ausgabe; im Protokoll des Notebooks steht allein der Fortschritt."""
    if protokoll is None:
        subprocess.run(befehl, check=True, cwd=ROOT, env=umgebung)
        return
    with protokoll.open("w", encoding="utf-8") as ziel, subprocess.Popen(befehl, cwd=ROOT, env=umgebung, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace") as p:
        for zeile in p.stdout:
            ziel.write(zeile)
            if re.fullmatch(r"\d+ Aufgaben fertig\n", zeile):
                print(zeile, end="", flush=True)
    if p.returncode:
        raise RuntimeError("Prüfstand abgebrochen; Einzelheiten nur im privaten Protokoll")


def messe(py: str, motor: str, server: Path, plan: dict, aus: Path, privat: list[str] | None = None, karten: str = "0", vorspann: bool = False) -> dict:
    import denkmodus
    import messung_qualitaet as M

    m = modell_des_motors(motor)
    ordner = M.waehle_ordner([Path("/tmp/modelle"), aus / "modelle"], m["bytes"])
    subprocess.run([py, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ordner), "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"], check=True)
    datei = next(ordner.rglob(m["datei"]))
    leer, spitze, fertig = vram_mib(karten), [0], threading.Event()

    def messen() -> None:
        while not fertig.wait(1.0):
            spitze[0] = max(spitze[0], vram_mib(karten))

    umgebung = {**os.environ, "CUDA_VISIBLE_DEVICES": karten}
    platte = []
    if vorspann:  # wie im Betrieb: Kopie des vorgerechneten Systemtexts, je Modell ein eigener Ordner
        stand = BETRIEB / f"stand-{motor}.json"
        stand.write_text(json.dumps({"modell": m["sha256"], "server": f"kaggle-bau karten {karten}", "kontext": plan["kontext_je_slot"], "kv": "f16/f16"}), encoding="utf-8")
        platte = ["--vorspann-ordner", str(BETRIEB / f"vorspann-{motor}"), "--vorspann-stand", str(stand)]
    faden = threading.Thread(target=messen, daemon=True)
    faden.start()
    with (BETRIEB / f"server-{motor}.log").open("wb") as log:
        p = subprocess.Popen(denkmodus.server_befehl(plan, str(server), datei, PORT, 0), stdout=log, stderr=subprocess.STDOUT, env=umgebung, cwd=BETRIEB, start_new_session=True)
        try:
            denkmodus.warte(f"http://127.0.0.1:{PORT}/health", p, 1200)
            ergebnis = aus / f"gpu-{motor}.json"
            pruefstand([py, str(ROOT / "tools" / "live" / "pruefstand.py"), "qualifizierung", "--motor", motor, "--vor-freigabe", "versiegelte Vorprüfung" if privat else "GPU-Gegenmessung", "--modell-url", f"http://127.0.0.1:{PORT}",
                        "--slot-ordner", str(BETRIEB / "slots"), "--geraet", "GPU", "--out", str(ergebnis), *platte, *(privat or [])], umgebung, aus / f"protokoll-{motor}.log" if privat else None)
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
    ap.add_argument("--satz", type=Path)
    ap.add_argument("--aufgaben", type=Path)
    ap.add_argument("--sha-satz", default="")
    ap.add_argument("--sha-aufgaben", default="")
    ap.add_argument("--karten", default="0", help="Grafikkarten, durch Komma getrennt; ein Modell über 13 GB braucht 0,1")
    ap.add_argument("--vorspann", action="store_true", help="mit Plattenordner für den vorgerechneten Systemtext, wie im Betrieb")
    a = ap.parse_args(argv)
    M.pruefe_commit(a.commit)
    privat = versiegelt(a.satz, a.aufgaben, a.sha_satz, a.sha_aufgaben)  # vor allem anderen: falsche Datei, kein Lauf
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
            alle[motor] = messe(py, motor, server, plan, aus, privat, a.karten, a.vorspann)
        except Exception as e:  # noqa: BLE001 - ein Modell, das nicht lädt, hält das andere nicht auf
            alle[motor] = {"fehler": type(e).__name__ if privat else f"{type(e).__name__}: {str(e)[:200]}"}  # eine Fehlermeldung nennt sonst Pfade oder Inhalte
        print(motor, json.dumps(alle[motor], ensure_ascii=False), flush=True)
        (aus / "zahlen.json").write_text(json.dumps(alle, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ERGEBNIS " + json.dumps(alle, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
