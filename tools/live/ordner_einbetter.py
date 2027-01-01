"""Baut das Embedding-Modell der Ordnersuche aus dem Original (core/ordner_einbetter.json) und prüft es. Nur in einem Prüflauf auf GitHub.

    python tools/live/ordner_einbetter.py bauen --out DIR        Original in der festgelegten Revision laden, mit dem festgelegten llama.cpp-Stand umwandeln, Größe und SHA-256 melden
    python tools/live/ordner_einbetter.py pruefen --modell F     Vektoren der GGUF (llama-server) gegen die des Originals
    python tools/live/ordner_einbetter.py rezept --modell F --aus R   Rezept für das Windows-Paket: Kopf der GGUF und Herkunft jedes Gewichts, keine Gewichte (vyvy_core/einbetter_bau.py)

Weicht eine eingetragene Größe oder Prüfsumme ab, endet `bauen` mit 1."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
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


def rezept(modell: Path, aus: Path) -> int:
    """Jedes Gewicht der gebauten Datei im Original wiederfinden: Nur was Bit für Bit aus ihm folgt, kommt ins Rezept; danach wird die Datei daraus neu gebaut und verglichen."""
    sys.path.insert(0, str(modell.resolve().parent / "llama.cpp" / "gguf-py"))  # derselbe Stand, der die Datei geschrieben hat
    import gguf

    from vyvy_core import einbetter_bau as EB

    k = konfiguration()
    quelle = modell.resolve().parent / k["repo"].split("/")[1] / k["original"]["datei"]
    if (quelle.stat().st_size, _summe(quelle)) != (k["original"]["bytes"], k["original"]["sha256"]):
        raise SystemExit("Das Original ist nicht die festgelegte Datei.")
    ganz = modell.read_bytes()
    gelesen = gguf.GGUFReader(str(modell))
    original = EB.Original(quelle)
    nach_zahl: dict[int, list[str]] = {}
    for name, e in original.kopf.items():
        nach_zahl.setdefault(math.prod(e["shape"]), []).append(name)
    gewichte, offen = [], []
    for t in sorted(gelesen.tensors, key=lambda t: t.data_offset):
        art = t.tensor_type.name
        daten = ganz[t.data_offset:t.data_offset + int(t.n_bytes)]
        for name in nach_zahl.get(int(t.n_elements), []):
            roh, von = original.lies(name)
            rechnung = "gleich" if art == von else {"F32": "f32", "Q8_0": "q8_0"}.get(art)
            if rechnung and EB.rechne(roh, von, rechnung) == daten:
                gewichte.append({"name": name, "rechnung": rechnung, "stelle": int(t.data_offset), "bytes": len(daten)})
                break
        else:
            offen.append(f"{t.name} ({art}, {int(t.n_elements)} Werte)")
    original.close()
    if offen:
        raise SystemExit("Ohne passendes Gewicht im Original: " + ", ".join(offen[:10]) + f" ({len(offen)} von {len(gelesen.tensors)})")
    plan = {"datei": k["datei"], "bytes": len(ganz), "sha256": _summe(modell), "gewichte": gewichte}
    aus.parent.mkdir(parents=True, exist_ok=True)
    aus.write_bytes(EB.packe_rezept(plan, ganz[:gewichte[0]["stelle"]]))
    probe = modell.with_name(modell.name + ".probe")
    EB.baue(aus, quelle, probe, plan["sha256"], sage=lambda s: None)
    probe.unlink()
    print("REZEPT " + json.dumps({"bytes": aus.stat().st_size, "gewichte": len(gewichte), "kopf_bytes": gewichte[0]["stelle"], "sha256": plan["sha256"]}), flush=True)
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
    r = sub.add_parser("rezept")
    r.add_argument("--modell", type=Path, required=True)
    r.add_argument("--aus", type=Path, required=True)
    a = ap.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Modelle werden nur in einem Prüflauf auf GitHub gebaut und geprüft, nicht auf eigenen Geräten.")
    if a.befehl == "rezept":
        return rezept(a.modell, a.aus)
    return bauen(a.out) if a.befehl == "bauen" else pruefen(a.modell)


if __name__ == "__main__":
    sys.exit(main())
