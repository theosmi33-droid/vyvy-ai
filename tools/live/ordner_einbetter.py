"""Baut das Embedding-Modell der Ordnersuche aus dem Original (core/ordner_einbetter.json) und prüft es. Nur in einem Prüflauf auf GitHub.

    python tools/live/ordner_einbetter.py bauen --out DIR        Original in der festgelegten Revision laden, mit dem festgelegten llama.cpp-Stand umwandeln, Größe und SHA-256 melden
    python tools/live/ordner_einbetter.py pruefen --modell F     Vektoren der GGUF (llama-server) gegen die des Originals

Weicht eine eingetragene Größe oder Prüfsumme ab, endet `bauen` mit 1."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

from vyvy_core import ordner_index as I  # noqa: E402

PROBEN = (
    "Die Kündigungsfrist beträgt drei Monate zum Ende eines Kalenderjahres.",
    "Wie lange habe ich Zeit, die Rechnung zu bezahlen?",
    "Mietvertrag Gewerberaum · § 4 Kaution\nDie Sicherheit beläuft sich auf 2.400,00 EUR.",
    "Protokoll der Sitzung vom 14.10.2026: Die Heizung wird im Herbst geprüft, verantwortlich ist der Hausdienst.",
    "Umlaute und Sonderzeichen: Maß, Öl, Zürich, § 12 Abs. 3, CHF 1'250.–",
)
MINDEST_KOSINUS = 0.999  # vor dem ersten Lauf festgelegt


def konfiguration() -> dict:
    return json.loads(I.KONFIGURATION.read_text(encoding="utf-8"))


def _summe(pfad: Path) -> str:
    h = hashlib.sha256()
    with pfad.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def original(ziel: Path) -> Path:
    k = konfiguration()
    muster = [x for n in ("config.json", "model.safetensors", "tokenizer*", "special_tokens_map.json", "vocab*", "merges.txt", "modules.json", "sentence_bert_config.json", "1_Pooling/*") for x in ("--pattern", n)]
    subprocess.run([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", k["repo"], "--revision", k["revision"], *muster, "--out", str(ziel / "geladen"), "--max-bytes", "450000000"], check=True)
    quelle = next((ziel / "geladen").rglob("model.safetensors")).parent
    fest = ziel / k["repo"].split("/")[1]  # der Ordnername geht in die Datei ein
    shutil.rmtree(fest, ignore_errors=True)
    shutil.copytree(quelle, fest)
    return fest


def bauen(ziel: Path) -> int:
    k = konfiguration()
    ziel = ziel.resolve()
    ziel.mkdir(parents=True, exist_ok=True)
    modell = original(ziel)
    llama = ziel / "llama.cpp"
    if not llama.is_dir():
        llama.mkdir()
        for befehl in (["init", "-q"], ["fetch", "-q", "--depth", "1", "https://github.com/ggml-org/llama.cpp", k["llama_cpp_commit"]], ["checkout", "-q", "FETCH_HEAD"]):
            subprocess.run(["git", "-C", str(llama), *befehl], check=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "-r", str(llama / "requirements" / "requirements-convert_hf_to_gguf.txt")], check=True)
    datei = ziel / k["datei"]
    subprocess.run([sys.executable, str(llama / "convert_hf_to_gguf.py"), modell.name, "--outfile", str(datei), "--outtype", k["outtype"]], check=True, cwd=ziel)
    ist = {"datei": datei.name, "bytes": datei.stat().st_size, "sha256": _summe(datei)}
    print("EINBETTER " + json.dumps(ist), flush=True)
    if k["sha256"] and (k["sha256"], k["bytes"]) != (ist["sha256"], ist["bytes"]):
        print("Die Datei weicht von der festgelegten Prüfsumme ab.", file=sys.stderr)
        return 1
    return 0


def server_aufruf() -> tuple[list[str], str | None]:
    """Der Modellserver des Live-Starts (festes Release mit Prüfsumme), mit dem AVX2-Rechenkern wie auf kleinen Büro-PCs."""
    import live

    if live.binaer_holen() != 0:
        raise SystemExit("Der Modellserver fehlt.")
    _, befehle = live.prozessor()
    aufruf, ordner = live.kern_aufruf(live.binaer_pfad(), "avx2", befehle)
    return aufruf, str(ordner) if ordner else None


def pruefen(modell: Path) -> int:
    import torch
    from transformers import AutoModel, AutoTokenizer

    ordner = modell.resolve().parent / konfiguration()["repo"].split("/")[1]
    tok, m = AutoTokenizer.from_pretrained(ordner), AutoModel.from_pretrained(ordner, torch_dtype=torch.float32).eval()
    aufruf, arbeit = server_aufruf()
    einbetter = I.Einbetter(befehl=tuple(aufruf), modell=str(modell), sha256=_summe(modell), arbeitsordner=arbeit)
    werte = []
    with einbetter.server() as ein, torch.no_grad():
        for t in PROBEN:
            v = torch.nn.functional.normalize(m(**tok(t, return_tensors="pt", truncation=True, max_length=1024)).last_hidden_state[0, 0], dim=0).tolist()
            werte.append(sum(a * b for a, b in zip(v, ein(t))))
    print("KOSINUS " + json.dumps([round(x, 6) for x in werte]), flush=True)
    return 0 if min(werte) >= MINDEST_KOSINUS else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    sub.add_parser("bauen").add_argument("--out", type=Path, required=True)
    sub.add_parser("pruefen").add_argument("--modell", type=Path, required=True)
    a = ap.parse_args(argv)
    # Kaggle ist ebenfalls eine Wegwerfmaschine in der Cloud; dort wird nur gebaut (Eigentümer 30.12.2026).
    kaggle = a.befehl == "bauen" and bool(os.environ.get("KAGGLE_KERNEL_RUN_TYPE"))
    if os.environ.get("GITHUB_ACTIONS") != "true" and not kaggle:
        raise SystemExit("Modelle werden nur in einem Prüflauf auf GitHub gebaut und geprüft, nicht auf eigenen Geräten.")
    return bauen(a.out) if a.befehl == "bauen" else pruefen(a.modell)


if __name__ == "__main__":
    sys.exit(main())
