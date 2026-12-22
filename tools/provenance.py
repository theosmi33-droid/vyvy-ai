#!/usr/bin/env python3
"""Provenance of model weights (owner decision 09.12.2026, technological sovereignty): the exact revision of a repository on the model hub and the SHA-256 of every file, kept in the repository, so that a weight file used
in any run can be traced to an immutable source and checked byte for byte. A moving branch name is never a reference: the revision is the commit id the hub reports.

    python tools/provenance.py snapshot <owner/repo> --out research/provenance/<name>.json [--revision <commit>] [--role original|official-quantised|third-party-quantised|vyvy] [--note "..."]
    python tools/provenance.py verify <provenance.json> <file> [<file> ...]       exit 0 only when every file's SHA-256 equals the recorded one
    python tools/provenance.py show <provenance.json>

A snapshot says what the hub said on that day. It proves neither that the weights are the maker's training result nor that training data or recipe are available: that is the modifiability audit
(tools/modifiability_audit.py) and is documented there, never assumed here.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

HUB = "https://huggingface.co"
WEIGHT_SUFFIX = (".safetensors", ".gguf", ".bin", ".pt", ".pth", ".onnx")


def fetch(path: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(HUB + path, headers={"User-Agent": "vyvy-provenance"}), timeout=60) as r:
        return json.loads(r.read())


def snapshot(repo: str, revision: str | None = None, role: str = "original", note: str = "", get=fetch, today: dt.date | None = None) -> dict:
    """The record of one repository at one revision. `get` is the network call (replaced in tests)."""
    info = get(f"/api/models/{repo}" + (f"/revision/{revision}" if revision else "") + "?blobs=true")
    if "error" in info or not info.get("sha"):
        raise ValueError(f"{repo}: {info.get('error', 'keine Revision')}")
    card = info.get("cardData") or {}
    files = []
    for s in info.get("siblings", []):
        lfs = s.get("lfs") or {}
        files.append({"path": s["rfilename"], "bytes": s.get("size"), "sha256": lfs.get("sha256"), "git_blob": s.get("blobId"), "weight": s["rfilename"].endswith(WEIGHT_SUFFIX)})
    return {"schema": 1, "repo": repo, "revision": info["sha"], "role": role, "license": card.get("license"), "license_name": card.get("license_name"), "base_model": card.get("base_model"), "datasets": card.get("datasets") or [], "gated": info.get("gated"),
            "library": info.get("library_name"), "tags": [t for t in (info.get("tags") or []) if t in ("gguf", "safetensors", "moe", "custom_code", "conversational", "text-generation")], "parameters": (info.get("safetensors") or {}).get("total"),
            "gguf_architecture": (info.get("gguf") or {}).get("architecture"), "files": sorted(files, key=lambda f: f["path"]), "last_modified": info.get("lastModified"),
            "recorded_on": (today or dt.date.today()).isoformat(), "note": note, "statement": "Stand der Modell-Plattform am Tag der Aufnahme; kein Beleg für Trainingsdaten, Trainingsrezept oder eine vollständige Reproduzierbarkeit des Ursprungstrainings"}


def sha256_file(path: Path, chunk: int = 1 << 24) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def verify(record: dict, files: list[Path]) -> list[str]:
    """Problems (empty = every file is the recorded one). A file that is not in the record, has no recorded hash or differs is a problem."""
    by_name = {f["path"]: f for f in record["files"]}
    problems = []
    for p in files:
        rec = by_name.get(p.name)
        if rec is None:
            problems.append(f"{p.name}: nicht im Eintrag")
        elif not rec.get("sha256"):
            problems.append(f"{p.name}: kein SHA-256 aufgenommen (kleine Datei, nur Git-Blob)")
        elif sha256_file(p) != rec["sha256"]:
            problems.append(f"{p.name}: SHA-256 weicht ab")
    return problems


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("repo")
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--revision")
    s.add_argument("--role", default="original", choices=["original", "official-quantised", "third-party-quantised", "vyvy"], help="official-quantised: vom Hersteller des Modells selbst; third-party-quantised: Umwandlung durch Dritte")
    s.add_argument("--note", default="")
    v = sub.add_parser("verify")
    v.add_argument("record", type=Path)
    v.add_argument("files", nargs="+", type=Path)
    sh = sub.add_parser("show")
    sh.add_argument("record", type=Path)
    a = p.parse_args(argv)
    if a.cmd == "snapshot":
        rec = snapshot(a.repo, a.revision, a.role, a.note)
        a.out.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{a.repo}@{rec['revision']}: {len(rec['files'])} Dateien, davon {sum(f['weight'] for f in rec['files'])} Gewichtsdateien")
        return 0
    rec = json.loads(a.record.read_text(encoding="utf-8"))
    if a.cmd == "show":
        print(json.dumps({k: v for k, v in rec.items() if k != "files"}, ensure_ascii=False, indent=1))
        for f in rec["files"]:
            if f["weight"]:
                print(f"  {f['path']} {f['bytes']} {f['sha256']}")
        return 0
    bad = verify(rec, a.files)
    print("\n".join(bad) if bad else "alle Dateien stimmen")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
