#!/usr/bin/env python3
"""One entry point for notebooks (Kaggle, Colab) and for a plain machine: fetch the public repository at a fixed commit, build llama-bench from a fixed runtime commit (CPU only), check the model file by SHA-256
and run tools/benchmark/run_benchmark.py. Nothing but the repository and the runtime source is downloaded, the model file must already be on the machine, no credential is read or written, results stay in
the output folder. Interruptible: every step skips work that is already done (existing checkout, existing build, existing result for the same thread count).

    python notebook_run.py --repo-commit <40 hex> --runtime-commit <40 hex> --model m.gguf --sha256 <64 hex> --model-name gemma-4-e2b --quantisation q40-ple-q3 \
        --provider kaggle --runner-type kaggle-cpu --out /kaggle/working/result [--workdir /tmp/vyvy-bench]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = "https://github.com/theosmi33-droid/vyvy-ai"
RUNTIME = "https://github.com/ggml-org/llama.cpp"
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def sh(argv: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(argv), flush=True)
    subprocess.run(argv, cwd=cwd, check=True)


def checkout(url: str, commit: str, dest: Path) -> None:
    if (dest / ".git").exists():
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=dest, capture_output=True, text=True).stdout.strip()
        if head == commit:
            return
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    sh(["git", "init", "-q"], dest)
    sh(["git", "remote", "add", "origin", url], dest)
    sh(["git", "fetch", "-q", "--depth", "1", "origin", commit], dest)
    sh(["git", "checkout", "-q", "FETCH_HEAD"], dest)


def build_bench(src: Path, build: Path, flags: list[str]) -> Path:
    exe = build / "bin" / "llama-bench"
    if exe.exists():
        return exe
    sh(["cmake", "-S", str(src), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=OFF", "-DLLAMA_CURL=OFF", "-DLLAMA_BUILD_TESTS=OFF", "-DLLAMA_BUILD_SERVER=OFF", "-DGGML_CUDA=OFF", "-DGGML_METAL=OFF", *flags])
    sh(["cmake", "--build", str(build), "-j", str(os.cpu_count() or 2), "--target", "llama-bench"])
    return exe


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo-commit", required=True)
    ap.add_argument("--runtime-commit", required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--sha256", required=True)
    ap.add_argument("--model-name", required=True)
    ap.add_argument("--quantisation", required=True)
    ap.add_argument("--provider", required=True)
    ap.add_argument("--runner-type", required=True)
    ap.add_argument("--threads", default="1,2,4")
    ap.add_argument("--variant", default="base")
    ap.add_argument("--cmake-flag", action="append", default=[])
    ap.add_argument("--workdir", type=Path, default=Path("/tmp/vyvy-bench"))
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if not (HEX40.match(a.repo_commit) and HEX40.match(a.runtime_commit) and HEX64.match(a.sha256)):
        raise SystemExit("Commit oder Prüfsumme ungültig")
    if any(not re.fullmatch(r"-D[A-Za-z0-9_]+=[A-Za-z0-9_./-]+", f) for f in a.cmake_flag):
        raise SystemExit("CMake-Option nicht zulässig")
    h = hashlib.sha256()
    with a.model.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    if h.hexdigest() != a.sha256:
        raise SystemExit(f"Prüfsumme der Modelldatei stimmt nicht: {h.hexdigest()}")
    checkout(REPO, a.repo_commit, a.workdir / "vyvy")
    checkout(RUNTIME, a.runtime_commit, a.workdir / "llama")
    exe = build_bench(a.workdir / "llama", a.workdir / "build", a.cmake_flag)
    cc = shutil.which("cc") or shutil.which("gcc") or "unbekannt"
    cmd = [sys.executable, str(a.workdir / "vyvy" / "tools" / "benchmark" / "run_benchmark.py"), "--bench", str(exe), "--model", str(a.model), "--model-name", a.model_name, "--quantisation", a.quantisation,
           "--provider", a.provider, "--runner-type", a.runner_type, "--git-commit", a.repo_commit, "--runtime-commit", a.runtime_commit, "--compiler", cc, "--compiler-flags", " ".join(a.cmake_flag) or "Standard",
           "--variant", a.variant, "--threads", a.threads, "--bandwidth", "--out", str(a.out)]
    sh(cmd)
    (a.out / "run.json").write_text(json.dumps({"repo_commit": a.repo_commit, "runtime_commit": a.runtime_commit, "model_sha256": a.sha256, "provider": a.provider, "cost_eur": 0.0}, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
