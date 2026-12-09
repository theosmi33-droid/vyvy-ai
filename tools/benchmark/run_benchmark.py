#!/usr/bin/env python3
"""CPU-only benchmark of one model file with `llama-bench`, written in the common result schema (tools/benchmark/schema.py). The same command runs on a GitHub runner, in a Kaggle or Colab notebook and on a
volunteer's PC. Only the measurement runs here: no network, nothing is sent anywhere. Synthetic prompts only (llama-bench's own token counts), no personal data.

    python tools/benchmark/run_benchmark.py --bench build/bin/llama-bench --model m.gguf --model-name gemma-4-e2b --quantisation q40-ple-q3 \
        --provider github-actions --runner-type ubuntu-24.04-arm --git-commit <sha> --runtime-commit <sha> --threads 1,2,4 --out result-dir

Writes `<out>/raw.jsonl` (every single repetition) and `<out>/summary.json` (one record per thread count, schema-valid, cost 0 EUR).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hardware_probe  # noqa: E402
import schema  # noqa: E402


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def run_bench(bench: str, model: Path, threads: int, n_prompt: int, n_gen: int, reps: int, extra: list[str], timeout: int = 1800) -> list[dict]:
    """The JSON rows of one llama-bench call (empty when it fails)."""
    argv = [bench, "-m", str(model), "-ngl", "0", "-t", str(threads), "-p", str(n_prompt), "-n", str(n_gen), "-r", str(reps), "-o", "json", *extra]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    if done.returncode != 0:
        return []
    try:
        return json.loads(done.stdout)
    except ValueError:
        return []


def records(args: argparse.Namespace, probe: dict, model_sha: str, raw: list[dict]) -> list[dict]:
    out = []
    for t in sorted({r["threads"] for r in raw}):
        mine = [r for r in raw if r["threads"] == t]
        pp = [r for r in mine if r["kind"] == "prefill"]
        tg = [r for r in mine if r["kind"] == "decode"]
        gen = [x["tokens_per_s"] for x in tg]
        # stddev_decode is the spread over the repetitions that llama-bench itself measured
        rec = {"schema_version": schema.SCHEMA_VERSION, "experiment_id": "", "git_commit": args.git_commit, "runtime_commit": args.runtime_commit, "model_name": args.model_name, "model_sha256": model_sha,
               "quantisation": args.quantisation, "provider": args.provider, "runner_type": args.runner_type, "cpu_model": probe["cpu_model"] or "unbekannt", "architecture": probe["architecture"],
               "physical_cores": probe["physical_cores"], "virtual_cores": probe["virtual_cores"], "threads": t, "ram_mb": probe["ram_mb"], "memory_bandwidth_gb_s": probe["memory_bandwidth_gb_s"], "simd": probe["simd"],
               "compiler": args.compiler, "compiler_flags": args.compiler_flags, "context_tokens": args.n_prompt, "variant": args.variant,
               "prefill_tokens_per_s": round(sum(x["tokens_per_s"] for x in pp) / len(pp), 2) if pp else None,
               "decode_tokens_per_s": round(sum(gen) / len(gen), 2) if gen else None,
               "time_to_first_token_s": round(args.n_prompt / (sum(x["tokens_per_s"] for x in pp) / len(pp)), 3) if pp and args.n_prompt else None,
               "stddev_decode": round(sum(x["stddev_ts"] for x in tg) / len(tg), 3) if tg else None, "repetitions": len(gen), "quality_status": "not_run", "security_status": None, "cost_eur": schema.COST_EUR,
               "measured_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        rec["experiment_id"] = schema.content_key(rec)
        out.append(schema.validate(rec))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bench", required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--model-name", required=True)
    ap.add_argument("--quantisation", required=True)
    ap.add_argument("--provider", required=True)
    ap.add_argument("--runner-type", required=True)
    ap.add_argument("--git-commit", default="unbekannt")
    ap.add_argument("--runtime-commit", default="unbekannt")
    ap.add_argument("--compiler", default="unbekannt")
    ap.add_argument("--compiler-flags", default="unbekannt")
    ap.add_argument("--variant", default="base")
    ap.add_argument("--threads", default="1,2,4")
    ap.add_argument("--n-prompt", type=int, default=256)
    ap.add_argument("--n-gen", type=int, default=64)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--bandwidth", action="store_true")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("extra", nargs="*", help="further llama-bench arguments after --")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    probe = hardware_probe.probe(a.bandwidth)
    (a.out / "hardware.json").write_text(json.dumps(probe, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    t0 = time.monotonic()
    model_sha = sha256_file(a.model)
    raw: list[dict] = []
    for t in sorted({int(x) for x in a.threads.split(",") if x.strip()}):
        for kind, n_p, n_g in (("decode", 0, a.n_gen), ("prefill", a.n_prompt, 0)):
            for row in run_bench(a.bench, a.model, t, n_p, n_g, a.reps, a.extra):
                raw.append({"threads": t, "kind": kind, "tokens_per_s": float(row.get("avg_ts") or 0.0), "stddev_ts": float(row.get("stddev_ts") or 0.0), "n_prompt": row.get("n_prompt"), "n_gen": row.get("n_gen")})
    with (a.out / "raw.jsonl").open("w", encoding="utf-8") as f:
        for r in raw:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    recs = records(a, probe, model_sha, raw)
    for r in recs:
        r["duration_s"] = round(time.monotonic() - t0, 1)
    (a.out / "summary.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in recs:
        print(f"{r['threads']:>2} Threads: Erzeugung {r['decode_tokens_per_s']} tok/s, Prompt {r['prefill_tokens_per_s']} tok/s")
    return 0 if recs else 1


if __name__ == "__main__":
    sys.exit(main())
