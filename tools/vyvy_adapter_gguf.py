#!/usr/bin/env python3
"""Kette vom trainierten Adapter bis zum Laden in der Laufzeit des Produkts.

Zwei Schritte, beide auf dem Runner (der Adapter verlässt ihn nie):

  convert  prüft die Adapterdateien gegen das Manifest des Trainings und wandelt sie mit
           convert_lora_to_gguf.py des festgelegten Laufzeit-Commits in eine GGUF-Datei;
           die Zahl der Tensoren muss der des Trainings entsprechen.
  probe    startet llama-server mit der eingefrorenen Modelldatei einmal ohne und einmal
           mit dem Adapter und stellt dieselben Fragen der Validierungsdaten (Temperatur 0).
           Belegt wird nur: lädt der Server den Adapter, antwortet er, ändert der Adapter
           etwas. Das ist keine Wirksamkeitsmessung; die macht der A/B-Vergleich auf Weg S.

Ausgabe sind Zahlen, Hashes und kurze Antworttexte, nie Gewichte.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def finde_adapter(roh: Path) -> Path:
    for kandidat in (roh / "adapter", roh):
        if (kandidat / "adapter_model.safetensors").is_file():
            return kandidat
    raise SystemExit("kein Adapterordner mit adapter_model.safetensors in " + str(roh))


def pruefe_gegen_manifest(adapter: Path, manifest: dict) -> None:
    erwartet = (manifest.get("adapter") or {}).get("datei_sha256") or {}
    if not erwartet:
        raise SystemExit("Manifest nennt keine Adapterdateien")
    for name, digest in erwartet.items():
        datei = adapter / name
        if not datei.is_file() or sha256(datei) != digest:
            raise SystemExit("Adapterdatei fehlt oder weicht vom Manifest ab: " + name)


def tensoren_der_gguf(pfad: Path, llama: Path) -> int:
    sys.path.insert(0, str(llama / "gguf-py"))
    from gguf import GGUFReader  # noqa: PLC0415

    return len(GGUFReader(str(pfad)).tensors)


def konvertiere(a: argparse.Namespace) -> int:
    roh = Path(a.raw)
    manifest = json.loads((roh / "manifest.json").read_text(encoding="utf-8"))
    adapter = finde_adapter(roh)
    pruefe_gegen_manifest(adapter, manifest)
    ziel = Path(a.out)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    befehl = [sys.executable, str(Path(a.llama) / "convert_lora_to_gguf.py"), "--base", a.base, "--outtype", "f16", "--outfile", str(ziel), str(adapter)]
    print("+", " ".join(befehl), flush=True)
    lauf = subprocess.run(befehl, capture_output=True, text=True)
    print(lauf.stdout[-3000:])
    print(lauf.stderr[-3000:])
    if lauf.returncode != 0 or not ziel.is_file():
        raise SystemExit("Konvertierung gescheitert, Exit " + str(lauf.returncode))
    n = tensoren_der_gguf(ziel, Path(a.llama))
    erwartet = (manifest.get("adapter") or {}).get("tensoren")
    befund = {"ereignis": "konvertiert", "gguf_bytes": ziel.stat().st_size, "gguf_sha256": sha256(ziel), "tensoren_gguf": n, "tensoren_training": erwartet, "llama_commit": a.commit}
    print(json.dumps(befund, ensure_ascii=False))
    Path(a.result).write_text(json.dumps(befund, ensure_ascii=False, indent=1), encoding="utf-8")
    if erwartet is not None and n != erwartet:
        raise SystemExit(f"Tensorzahl weicht ab: GGUF {n}, Training {erwartet}")
    return 0


def frage(port: int, nachrichten: list[dict], n: int = 160) -> str:
    daten = json.dumps({"messages": nachrichten, "temperature": 0, "seed": 1, "max_tokens": n, "chat_template_kwargs": {"enable_thinking": False}}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=daten, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]


def starte(server: str, modell: str, port: int, log: Path, lora: str | None):
    befehl = [server, "-m", modell, "--host", "127.0.0.1", "--port", str(port), "-c", "4096", "-t", "4", "-np", "1"]
    if lora:
        befehl += ["--lora", lora]
    prozess = subprocess.Popen(befehl, stdout=log.open("w"), stderr=subprocess.STDOUT)
    ende = time.time() + 300
    while time.time() < ende:
        if prozess.poll() is not None:
            raise SystemExit("Server beendet sich beim Start: " + log.read_text()[-1500:])
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status == 200:
                    return prozess
        except Exception:
            time.sleep(2)
    prozess.kill()
    raise SystemExit("Server wird nicht bereit")


def probe(a: argparse.Namespace) -> int:
    beispiele = [json.loads(z) for z in Path(a.val).read_text(encoding="utf-8").splitlines() if z.strip()][: a.n]
    fragen = [(b["id"], b["messages"][:-1], b["messages"][-1]["content"]) for b in beispiele]
    ergebnis: dict = {"ereignis": "probe", "lora": a.lora and Path(a.lora).name, "fragen": []}
    antworten: dict[str, list[str]] = {}
    for name, lora in (("ohne", None), ("mit", a.lora)):
        log = Path(a.logdir) / f"server-{name}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        prozess = starte(a.server, a.model, a.port, log, lora)
        try:
            antworten[name] = [frage(a.port, m) for _, m, _ in fragen]
        finally:
            prozess.terminate()
            prozess.wait(timeout=30)
    text = (Path(a.logdir) / "server-mit.log").read_text(errors="replace")
    lora_zeilen = [z for z in text.splitlines() if "lora" in z.lower()]
    ergebnis["adapter_im_serverlog"] = [z[:200] for z in lora_zeilen if "fallback" not in z][:6] or [z[:200] for z in lora_zeilen][:2]
    ergebnis["lora_zeilen_mit_ausweichen_auf_cpu"] = sum(1 for z in lora_zeilen if "fallback" in z)
    for i, (name, _, ziel) in enumerate(fragen):
        ergebnis["fragen"].append({"id": name, "ziel": ziel, "ohne": antworten["ohne"][i], "mit": antworten["mit"][i]})
    ergebnis["antworten_geaendert"] = sum(1 for f in ergebnis["fragen"] if f["ohne"] != f["mit"])
    ergebnis["leere_antworten_mit"] = sum(1 for f in ergebnis["fragen"] if not f["mit"].strip())
    ergebnis["gleich_ziel_ohne"] = sum(1 for f in ergebnis["fragen"] if f["ohne"].strip() == f["ziel"].strip())
    ergebnis["gleich_ziel_mit"] = sum(1 for f in ergebnis["fragen"] if f["mit"].strip() == f["ziel"].strip())
    print(json.dumps(ergebnis, ensure_ascii=False, indent=1))
    Path(a.result).write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")
    if not ergebnis["adapter_im_serverlog"] or ergebnis["leere_antworten_mit"]:
        raise SystemExit("Adapter nicht nachweislich geladen oder leere Antworten")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    teil = ap.add_subparsers(dest="cmd", required=True)
    c = teil.add_parser("convert")
    c.add_argument("--raw", required=True)
    c.add_argument("--base", required=True)
    c.add_argument("--llama", required=True)
    c.add_argument("--commit", default="")
    c.add_argument("--out", required=True)
    c.add_argument("--result", required=True)
    p = teil.add_parser("probe")
    p.add_argument("--server", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--lora", required=True)
    p.add_argument("--val", required=True)
    p.add_argument("--n", type=int, default=6)
    p.add_argument("--port", type=int, default=8099)
    p.add_argument("--logdir", required=True)
    p.add_argument("--result", required=True)
    a = ap.parse_args()
    return konvertiere(a) if a.cmd == "convert" else probe(a)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    raise SystemExit(main())
