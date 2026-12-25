"""Vyvy auf einer kostenlosen Kaggle-GPU bereitstellen, damit ein Prüfer es im selben privaten Notebook von außen befragen kann. Der Prüfsatz und die Antworten bleiben im Notebook: Dieses Programm sendet nichts und
schreibt keine Frage und keine Antwort in ein Protokoll.

    !git clone -q https://github.com/theosmi33-droid/vyvy-ai /kaggle/working/repo && git -C /kaggle/working/repo checkout -q <COMMIT>
    !python /kaggle/working/repo/tools/kaggle/blackbox.py start --commit <COMMIT> [--motor gemma-4-12b-qat]
    !python /kaggle/working/repo/tools/live/blackbox.py --datei beleg.pdf --frage "Stimmt die Rechnung?" --land AT > antwort.json
    !python /kaggle/working/repo/tools/kaggle/blackbox.py probe        drei erfundene Scans: liest die Texterkennung Nummer und Betrag, kommt ein vollständiges JSON zurück?
    !python /kaggle/working/repo/tools/kaggle/blackbox.py stop

Notebook: privat, Internet an, Accelerator GPU T4 x2 oder P100. Der Start baut den Modellserver und lädt das Modell (gemessen am 24.12.2026: 39 Minuten), danach bleibt Vyvy bis zum Ende der Sitzung oder bis `stop` bereit. Zeiten dieser GPU
gelten nicht für die Zielhardware."""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "kaggle")]
BETRIEB = Path(os.environ.get("VYVY_BLACKBOX", "/tmp/vyvy-blackbox"))  # außerhalb von /kaggle/working: Dateien und Zustände der Gespräche gehören nicht in die gespeicherte Ausgabe des Notebooks
P_MODELL, P_DIENST = 8080, 8000
OCR = ("pypdfium2==5.6.0", "pytesseract==0.3.13")  # wie in tests.yml; die Messungen ohne Scans brauchen sie nicht

PROBEN = (  # erfunden; gedreht und verrauscht wie ein eingescanntes Blatt
    ("probe-de.pdf", "DE", 0.6, "Wie lautet die Rechnungsnummer und wie hoch ist der Gesamtbetrag?", ("RE-2026-311", "714,00"),
     ["Malerbetrieb Musterhain GmbH", "Beispielweg 4, 00000 Musterstadt", "", "RECHNUNG RE-2026-311", "Rechnungsdatum: 14.12.2026", "", "Wände streichen          40 m²  x  15,00 EUR     600,00 EUR", "",
      "Summe netto              600,00 EUR", "19 % USt                 114,00 EUR", "Rechnungsbetrag          714,00 EUR"]),
    ("probe-at.pdf", "AT", -0.8, "Welche Nummer hat der Lieferschein, und wie viele Fliesen wurden geliefert?", ("LS 4711", "120"),
     ["Fliesen Beispiel OG", "Probegasse 9, 0000 Musterdorf", "", "LIEFERSCHEIN LS 4711", "Datum: 15.12.2026", "", "120 Stk     Bodenfliese grau 60x60", "8 Sack      Fliesenkleber flex", "", "Ware übernommen"]),
    ("probe-ch.pdf", "CH", 0.4, "Stimmt diese Rechnung?", ("972.90", "900"),
     ["Gärtnerei Muster AG", "Übungsstrasse 1, 0000 Beispielwil", "", "RECHNUNG 2026-58", "Rechnungsdatum: 16.12.2026", "", "Heckenschnitt        10 Std.  x  CHF 90.00      800.00", "",
      "Total exkl. MWST     CHF 900.00", "MWST 8.1 %           CHF 72.90", "Total inkl. MWST     CHF 972.90"]),
)


def scan(zeilen: list[str], grad: float) -> bytes:
    import random

    import reportlab
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    bild = Image.new("L", (1654, 2339), 250)
    stift, schrift = ImageDraw.Draw(bild), ImageFont.truetype(str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"), 32)
    for i, z in enumerate(zeilen):
        stift.text((130, 170 + 78 * i), z, fill=25, font=schrift)
    zufall = random.Random(7)
    for _ in range(5000):
        stift.point((zufall.randrange(1654), zufall.randrange(2339)), fill=zufall.randrange(60, 200))
    b = io.BytesIO()
    bild.rotate(grad, fillcolor=250, resample=Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(0.5)).save(b, "PDF", resolution=200.0)
    return b.getvalue()


def texterkennung(py: str) -> None:
    """Gefragt wird das Produkt selbst, mit dem Python des Dienstes: Das Programm tesseract allein genügt nicht (Kaggle Version 14, 24.12.2026: 0 von 3 Scans gelesen, zwei Bibliotheken fehlten)."""
    def bereit() -> bool:
        return subprocess.run([py, "-c", "import sys; from vyvy_core import buerodatei as b; sys.exit(not b.ocr_verfuegbar())"], cwd=ROOT).returncode == 0

    if bereit():
        return
    subprocess.run(["apt-get", "update", "-qq"], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["apt-get", "install", "-y", "-qq", "tesseract-ocr", "tesseract-ocr-deu"], check=True, stdout=subprocess.DEVNULL)
    if not bereit():
        raise SystemExit("Die Texterkennung ist nicht eingerichtet: tesseract mit deutschem Sprachpaket, pypdfium2 und pytesseract werden gebraucht.")


def start(a) -> int:
    import denkmodus
    import messung_qualitaet as M

    M.pruefe_commit(a.commit)
    if (BETRIEB / "pids").exists():
        raise SystemExit("Vyvy läuft hier schon: zuerst „stop“.")
    plan, wahl = M.lade_plan(), SimpleNamespace(commit=a.commit, modell="qwen35-9b", arch="", trotzdem=False)
    if a.motor != "basis":
        import pruefstand_gpu

        anderes = pruefstand_gpu.modell_des_motors(a.motor)  # vor dem Bau: ein Tippfehler soll nicht erst nach 30 Minuten auffallen
        plan = {**plan, "slots": 2, "kontext_je_slot": 8192}
    info = M.schritt_umgebung(wahl, a.arbeit)
    py, m = M.python_312(a.arbeit, OCR), M.modell(plan, "qwen35-9b")
    texterkennung(py)  # vor dem Bau, der über eine halbe Stunde dauert
    server = M.schritt_bauen(wahl, a.arbeit, info["arch"])
    modelle = M.waehle_ordner([Path("/tmp/modelle"), a.arbeit / "modelle"], m["bytes"])
    if a.motor == "basis":
        M.lauf(M.messwerkzeug(py, a.arbeit, modelle, server, "Kaggle", "kontrast", "laden", m["key"]), cwd=ROOT)
    else:
        m = anderes
        modelle = M.waehle_ordner([Path("/tmp/modelle"), a.arbeit / "modelle"], m["bytes"])
        subprocess.run([py, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(modelle), "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"], check=True)
    (BETRIEB / "slots").mkdir(parents=True, exist_ok=True, mode=0o700)
    umgebung = {**os.environ, "CUDA_VISIBLE_DEVICES": "0", "VYVY_STAND": a.commit}
    p = []
    try:
        with (BETRIEB / "server.log").open("wb") as s_log, (BETRIEB / "dienst.log").open("wb") as d_log:
            p.append(subprocess.Popen(denkmodus.server_befehl(plan, str(server), next(modelle.rglob(m["datei"])), P_MODELL, 0), stdout=s_log, stderr=subprocess.STDOUT, env=umgebung, cwd=BETRIEB, start_new_session=True))
            denkmodus.warte(f"http://127.0.0.1:{P_MODELL}/health", p[0], 1200)
            p.append(subprocess.Popen([py, "-m", "vyvy_core.dienst", "--server-url", f"http://127.0.0.1:{P_MODELL}", "--port", str(P_DIENST), "--pack", "qwen3.5-9b", "--frist", "880", "--rate", "600", "--daten", str(BETRIEB / "daten"),
                                       "--slot-ordner", str(BETRIEB / "slots"), "--nativ"], stdout=d_log, stderr=subprocess.STDOUT, env=umgebung, cwd=ROOT, start_new_session=True))
            denkmodus.warte(f"http://127.0.0.1:{P_DIENST}/health", p[1], 120)
    except BaseException:
        for x in p:
            x.terminate()
        for log in ("server.log", "dienst.log"):
            if (BETRIEB / log).is_file():
                print(f"--- {log}\n" + "\n".join((BETRIEB / log).read_text(encoding="utf-8", errors="replace").splitlines()[-25:]))
        raise
    (BETRIEB / "pids").write_text(" ".join(str(x.pid) for x in reversed(p)))
    print(f"Vyvy {a.commit[:8]} mit {m['datei']} ist bereit: python tools/live/blackbox.py --datei … --frage … --land DE|AT|CH")
    return 0


def stop() -> int:
    pids = [int(x) for x in (BETRIEB / "pids").read_text().split()] if (BETRIEB / "pids").exists() else []
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    time.sleep(5 if pids else 0)
    shutil.rmtree(BETRIEB, ignore_errors=True)
    print("Beendet, Dateien und Zustände der Gespräche sind gelöscht.")
    return 0


def gelesen(d: dict, erwartet: tuple[str, ...]) -> bool:
    """Alle Seiten gelesen, und jede erwartete Angabe steht in den Befunden oder im Text; Vyvy schreibt 972.90 vom Schweizer Beleg als 972,90."""
    text = (json.dumps(d["codebefunde"], ensure_ascii=False) + d["volltext"]).replace(".", ",")
    return bool(d["codebefunde"]) and all(c["gelesen"] for c in d["codebefunde"]) and all(e.replace(".", ",") in text for e in erwartet)


def probe(url: str) -> int:
    gut = 0
    with tempfile.TemporaryDirectory() as t:
        for name, land, grad, frage, erwartet, zeilen in PROBEN:
            p = Path(t) / name
            p.write_bytes(scan(zeilen, grad))
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "live" / "blackbox.py"), "--datei", str(p), "--frage", frage, "--land", land, "--url", url], capture_output=True, text=True)
            d = json.loads(r.stdout)
            ok = r.returncode == 0 and gelesen(d, erwartet)
            gut += ok
            print(f"=== {name}: {'gelesen' if ok else 'NICHT GELESEN, erwartet ' + ', '.join(erwartet)}\n{json.dumps(d, ensure_ascii=False, indent=1)}")
    print(f"Texterkennung und Aufruf: {gut} von {len(PROBEN)}")
    return 0 if gut == len(PROBEN) else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    s = sub.add_parser("start")
    s.add_argument("--commit", required=True)
    s.add_argument("--arbeit", type=Path, default=Path("/kaggle/working"))
    s.add_argument("--motor", default="basis", help="basis (Qwen3.5-9B) oder ein Paket aus core/model_registry.json (pruefstand), z. B. gemma-4-12b-qat")
    sub.add_parser("probe").add_argument("--url", default=f"http://127.0.0.1:{P_DIENST}")
    sub.add_parser("stop")
    a = ap.parse_args(argv)
    return start(a) if a.befehl == "start" else probe(a.url) if a.befehl == "probe" else stop()


if __name__ == "__main__":
    raise SystemExit(main())
