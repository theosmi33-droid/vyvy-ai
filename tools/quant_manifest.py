#!/usr/bin/env python3
"""Manifest of one reproducible quantisation run: what went in (original revision, converter commit, calibration text hash, tool versions) and what came out (every file with
size and SHA-256, effective bits per weight of the whole file). The manifest is what the model registry stores next to the weights.

    python tools/quant_manifest.py --out manifest.json --source-repo Qwen/Qwen3.5-4B --source-revision <sha> --fork-commit <sha> --calibration calib.txt --params N FILE...
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 24):
            h.update(chunk)
    return h.hexdigest()


def build(files: list[Path], *, source_repo: str, source_revision: str, fork_commit: str, calibration: Path | None, params: int | None, extra: dict | None = None) -> dict:
    out = []
    for f in sorted(files):
        size = f.stat().st_size
        out.append({"file": f.name, "bytes": size, "sha256": sha256_of(f), "effective_bits_per_weight": round(size * 8 / params, 3) if params else None})
    return {"created": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": {"repo": source_repo, "revision": source_revision}, "converter_and_quantizer_commit": fork_commit,
            "calibration_text_sha256": sha256_of(calibration) if calibration and calibration.exists() else None, "calibration_chars": calibration.stat().st_size if calibration and calibration.exists() else None,
            "files": out, "note": "effective bits per weight = whole file bits / parameter count (scales, embeddings and higher-precision tensors included)", **(extra or {})}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--source-repo", required=True)
    p.add_argument("--source-revision", required=True)
    p.add_argument("--fork-commit", required=True)
    p.add_argument("--calibration", type=Path)
    p.add_argument("--params", type=int)
    a = p.parse_args(argv)
    a.out.write_text(json.dumps(build(a.files, source_repo=a.source_repo, source_revision=a.source_revision, fork_commit=a.fork_commit, calibration=a.calibration, params=a.params), indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
