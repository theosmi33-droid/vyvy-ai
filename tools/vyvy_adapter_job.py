#!/usr/bin/env python3
"""Schreibt einen privaten Kaggle-Kernel, der den Vyvy-Adapter (tools/vyvy_adapter_train.py) von einem festen Commit trainiert.

Der Kernel klont dieses öffentliche Repository auf genau den Commit, installiert die Trainingsbibliotheken und startet den Trainer. Er enthält keine Zugangsdaten. Der Ausgabeordner
(/kaggle/working) bleibt privat beim Konto; Gewichte oder Adapter gehen nie in ein öffentliches Artefakt.

    python tools/vyvy_adapter_job.py --dir job --owner KONTO --repo OWNER/REPO --commit SHA --mode smoke|full
Gibt die Kernel-Kennung (Konto/Name) auf stdout aus.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kaggle_job  # noqa: E402

SLUG = "vyvy-adapter-e2b"
ENTRY = '''\
# Erzeugt von tools/vyvy_adapter_job.py. Läuft auf Kaggle, nicht im Repository.
import os
import subprocess
import sys

REPO = {repo}
COMMIT = {commit}
MODE = {mode}
SRC = "/tmp/vyvy"
OUT = "/kaggle/working"
ENV = dict(os.environ, CUDA_VISIBLE_DEVICES="0", HF_HOME="/tmp/hf", VYVY_COMMIT=COMMIT, TOKENIZERS_PARALLELISM="false")


def sh(*args):
    print("+", " ".join(args), flush=True)
    subprocess.run(args, check=True, env=ENV)


sh("git", "clone", "--quiet", "https://github.com/" + REPO, SRC)
sh("git", "-C", SRC, "checkout", "--quiet", COMMIT)
sh(sys.executable, "-m", "pip", "install", "-q", "transformers", "peft", "accelerate", "huggingface_hub", "safetensors", "sentencepiece")
# Kaggle's image carries torchao 0.10.0; peft (current) refuses it with an ImportError when it injects the adapter (kernel log 18.12.2026, smoke 1): the library is not needed here.
sh(sys.executable, "-m", "pip", "uninstall", "-y", "torchao")
sh(sys.executable, "-m", "pip", "freeze")
args = [sys.executable, SRC + "/tools/vyvy_adapter_train.py", "--out", OUT, "--data", SRC + "/data/train_vyvy"]
if MODE == "smoke":
    args.append("--smoke")
sh(*args)
'''


def write_job(folder: Path, owner: str, repo: str, commit: str, mode: str) -> str:
    if not kaggle_job.SHA.match(commit):
        raise SystemExit("commit muss ein voller 40-stelliger SHA sein")
    if not kaggle_job.REPO.match(repo):
        raise SystemExit("repo muss OWNER/NAME sein")
    if not re.match(r"^[A-Za-z0-9_-]+$", owner):
        raise SystemExit("owner muss ein Kaggle-Konto sein")
    if mode not in ("smoke", "full"):
        raise SystemExit("mode: smoke oder full")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "train.py").write_text(ENTRY.format(repo=json.dumps(repo), commit=json.dumps(commit), mode=json.dumps(mode)), encoding="utf-8")
    kaggle_job.write_metadata(folder, f"{owner}/{SLUG}", SLUG, "train.py", machine_shape=False)
    return f"{owner}/{SLUG}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--owner", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--mode", required=True, choices=("smoke", "full"))
    a = ap.parse_args()
    print(write_job(Path(a.dir), a.owner, a.repo, a.commit, a.mode))
    return 0


if __name__ == "__main__":
    sys.exit(main())
