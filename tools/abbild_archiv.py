#!/usr/bin/env python3
"""Das geprüfte Abbild des Dienstes als Archiv mit seinen Kennungen (service-check.yml), für die Abnahme.

    python tools/abbild_archiv.py sichern vyvy-dienst ORDNER --bauprotokoll bau.txt    schreibt ORDNER/vyvy-dienst-<Architektur>.tar und ORDNER/abbild.json
    python tools/abbild_archiv.py laden ORDNER                                         prüft die SHA-256, lädt das Archiv in Docker und vergleicht die Kennung

Ein Neubau aus demselben Commit ergibt eine andere Kennung (Stände der Ubuntu-Pakete, Zeitstempel). Wer das Abbild abnimmt, lädt deshalb dieses Archiv und baut nicht neu.
Welche Zahl Docker als Kennung nennt, hängt von seinem Speicher ab: der von containerd (Standard seit Docker 29) nennt das Manifest, der klassische die Konfiguration. Beide stehen im Archiv und in abbild.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HINWEIS = "Ein Neubau ergibt eine andere Kennung, auch aus demselben Commit. Geprüft und übergeben ist genau dieses Archiv: SHA-256 vergleichen, mit docker load laden, nicht neu bauen."


def docker(*args: str) -> str:
    return subprocess.run(["docker", *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def sha256(datei: Path) -> str:
    with datei.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def kennungen(archiv: Path) -> dict[str, str]:
    """Die Kennungen, die im Archiv selbst stehen. Je nach Fassung von Docker fehlt eine der beiden Dateien; dann fehlt auch die Angabe."""
    out = {}
    with tarfile.open(archiv) as t:
        namen = set(t.getnames())
        for schluessel, datei, muster in (("konfiguration", "manifest.json", r'"Config":\s*"(?:blobs/sha256/)?([0-9a-f]{64})'), ("manifest", "index.json", r'"digest":\s*"sha256:([0-9a-f]{64})')):
            if datei in namen and (m := re.search(muster, t.extractfile(datei).read().decode())):
                out[schluessel] = f"sha256:{m[1]}"
    return out


def sichern(abbild: str, ordner: Path, bauprotokolle: list[Path]) -> dict:
    info = json.loads(docker("image", "inspect", abbild))[0]
    ordner.mkdir(parents=True, exist_ok=True)
    archiv = ordner / f"{abbild}-{info['Architecture']}.tar"
    docker("save", "-o", str(archiv), abbild)
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in bauprotokolle)
    d = {
        "abbild": abbild,
        "architektur": f"{info['Os']}/{info['Architecture']}",
        "commit": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip(),
        "kennung": info["Id"],
        **kennungen(archiv),
        "groesse_bytes": info["Size"],
        "archiv": archiv.name,
        "archiv_bytes": archiv.stat().st_size,
        "archiv_sha256": sha256(archiv),
        "modellserver": {"repo": "ggml-org/llama.cpp", "commit": json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))["server"]["commit"]},
        "basisabbild": sorted(set(re.findall(r"\bFROM (\S+@sha256:[0-9a-f]{64})", text))),
        "hinweis": HINWEIS,
    }
    (ordner / "abbild.json").write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return d


def laden(ordner: Path) -> str:
    d = json.loads((ordner / "abbild.json").read_text(encoding="utf-8"))
    archiv = ordner / d["archiv"]
    if (ist := sha256(archiv)) != d["archiv_sha256"]:
        raise SystemExit(f"{archiv.name}: SHA-256 {ist} statt {d['archiv_sha256']}, das Archiv ist verändert oder unvollständig")
    docker("load", "-i", str(archiv))
    kennung = json.loads(docker("image", "inspect", d["abbild"]))[0]["Id"]
    if kennung not in {d["kennung"], *kennungen(archiv).values()}:
        raise SystemExit(f"{d['abbild']} hat die Kennung {kennung}, im Archiv steht {d['kennung']}: anderes Abbild")
    return kennung


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    s = sub.add_parser("sichern")
    s.add_argument("abbild")
    s.add_argument("ordner", type=Path)
    s.add_argument("--bauprotokoll", type=Path, nargs="*", default=[], help="Ausgabe von docker build; daraus kommt der Digest des Basisabbilds")
    sub.add_parser("laden").add_argument("ordner", type=Path)
    a = ap.parse_args(argv)
    if a.befehl == "sichern":
        print(json.dumps(sichern(a.abbild, a.ordner, a.bauprotokoll), ensure_ascii=False, indent=1))
    else:
        print(f"Aus dem Archiv geladen, SHA-256 stimmt, Kennung {laden(a.ordner)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
