#!/usr/bin/env python3
"""Plan a training run: size, sweep, time budget and the adapter name.

The name is a hash of everything that decides the result (training data, the
prompt for this model size, the trainer, sweep, budget, epochs), so the same
input is never trained twice and any change trains anew. Used by train.yml and
by the Collect scheduler, so both agree on what is missing.

    python tools/plan_train.py Qwen/Qwen2.5-1.5B-Instruct
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / "tools"))

import bench  # noqa: E402

# Same effective batch (16) for both; 7B uses small device batches so the 4-bit
# model, activations and optimizer fit a 16 GB T4.
#
# "where" decides the GPU: 1.5B runs on one free Colab T4 (train-colab.yml), so
# the weekly Kaggle quota stays with 7B and the teacher synthesis. On Colab it
# trains one config only — rank 16, lr 2e-4 won every 1.5B sweep so far — and stops
# after 100 minutes (--stop-after, best checkpoint kept): a free Colab session dropped
# the connection after about two hours on 21.11.2026, and setup takes about 20 minutes.
PLANS = {
    "Qwen/Qwen2.5-1.5B-Instruct": {"size": "1.5b", "budget": 100, "sweep": "rank=16;lr=2e-4",
                                   "batch": 8, "grad_accum": 2, "gpus": 1, "gpus_after_7b": False,
                                   "where": "colab"},
    # 7B: one config, at most two epochs. On 16.11. the first of six configs needed about
    # 15 h at 4 epochs (409 steps per epoch, about 32 s per step on one T4), so the kernel
    # was ended without an adapter. Two epochs are about 8 h; the kernel's --stop-after
    # ends training cleanly before Kaggle ends the session.
    "Qwen/Qwen2.5-7B-Instruct": {"size": "7b", "budget": 600, "sweep": "rank=16;lr=2e-4", "max_epochs": 2,
                                 "batch": 2, "grad_accum": 8, "gpus": 1, "gpus_after_7b": True,
                                 "where": "kaggle"},
}
#: Workflow that trains a plan, by where it runs.
WORKFLOW = {"kaggle": "train.yml", "colab": "train-colab.yml"}
# 1.5B first (free Colab, every round); 7B only after the 1.5B adapter of the same
# training data was promising (tools/loop_guard.py seven_b_ready): one 7B run costs
# about 630 of the 1800 Kaggle minutes of a week.
ORDER = ["Qwen/Qwen2.5-1.5B-Instruct", "Qwen/Qwen2.5-7B-Instruct"]


def grid_size(sweep: str) -> int:
    """Number of grid configs in a sweep like "rank=16,32;lr=2e-4,1e-4" (as training/train_lora.py reads it)."""
    n = 1
    for part in filter(None, (s.strip() for s in sweep.split(";"))):
        n *= len([x for x in part.partition("=")[2].split(",") if x.strip()])
    return n


def train_files() -> list[Path]:
    """What training reads: the lines, the contract 2 relabelling of the contract 1 lines and the quarantine of lines near an evaluation set."""
    folder = ROOT / "data" / "train"
    return sorted(folder.glob("*.jsonl")) + [f for f in [folder / "relabel_v2.json", folder / "quarantine_c2_sets.json"] if f.exists()]


def plan(base: str, epochs: float = 4) -> dict:
    if base not in PLANS:
        raise SystemExit(f"unknown base model: {base}")
    p = dict(PLANS[base], base=base, epochs=min(epochs, PLANS[base].get("max_epochs", epochs)))
    h = hashlib.sha256()
    for f in train_files():
        h.update(f.read_bytes())
    h.update(bench.PROMPTS[bench.prompt_for(base)].encode("utf-8"))
    h.update((ROOT / "training" / "train_lora.py").read_bytes())
    h.update(f"{p['sweep']} {p['budget']} {p['epochs']:g}".encode())
    p["name"] = f"vyvy-{p['size']}-d{h.hexdigest()[:8]}"
    return p


def inputs(base: str) -> tuple[dict, str]:
    """What decides whether a base model needs training: training files and prompt."""
    files = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in train_files()}
    prompt = hashlib.sha256(bench.PROMPTS[bench.prompt_for(base)].encode("utf-8")).hexdigest()
    return files, prompt


def trained_release(repo: str, base: str) -> str | None:
    """Tag of a release (accepted or candidate) trained the way this plan trains today.

    Decided by the release manifest, not the name: same base, same training files,
    same prompt and the same sweep budget. Trainer bug fixes therefore do not
    retrain a model, while new data, a new prompt or a new sweep plan do.
    """
    import subprocess

    files, prompt = inputs(base)
    budget = PLANS[base]["budget"]
    out = subprocess.run(["gh", "release", "list", "--repo", repo, "--limit", "100", "--json", "tagName"],
                         capture_output=True, text=True)
    for tag in [r["tagName"] for r in json.loads(out.stdout or "[]")]:
        got = subprocess.run(["gh", "release", "download", tag, "--repo", repo, "--pattern", "manifest.json",
                              "--output", "-"], capture_output=True, text=True)
        try:
            m = json.loads(got.stdout)
        except json.JSONDecodeError:
            continue
        if (m.get("base") == base and m.get("train_files") == files and m.get("prompt_sha256") == prompt
                and m.get("time_budget_min") == budget):
            return tag
    return None


def seven_b_passed(repo: str) -> bool:
    """True once a 7B run trained an adapter (any release vyvy-7b-…, candidate or not).

    Two GPUs per run (one sweep shard each) stay off until then: the 7B runs of
    07.11. failed on one GPU (bitsandbytes), and a failure on two GPUs would not
    tell whether the library or the split is to blame.
    """
    import subprocess

    out = subprocess.run(["gh", "release", "list", "--repo", repo, "--limit", "100", "--json", "tagName"],
                         capture_output=True, text=True)
    return any(r["tagName"].startswith("vyvy-7b-") for r in json.loads(out.stdout or "[]"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Plan a training run")
    ap.add_argument("base")
    ap.add_argument("--epochs", type=float, default=4)
    ap.add_argument("--repo", help="also report a release already trained on today's data and prompt")
    args = ap.parse_args(argv)
    p = plan(args.base, args.epochs)
    if args.repo:
        # The loop's lock comes first: without the user's release in data/loop_state.json
        # no run starts, also not one started by a push (tools/loop_guard.py gate).
        import datetime as dt

        import loop_guard
        p["gate_ok"], p["gate"] = loop_guard.gate(
            loop_guard.load_state(), loop_guard.release_history(args.repo), args.base,
            dt.datetime.now(dt.timezone.utc).isoformat(), loop_guard.fingerprint(),
            loop_guard.small_verdict_on_same_data(args.repo) if args.base == loop_guard.SEVEN_B else None)
        if p["gate_ok"]:
            # An extra condition, never a replacement: the data must name every intent of the contract.
            import train_coverage

            p["gate_ok"], p["gate"] = train_coverage.check()
        if not p["gate_ok"]:
            print(json.dumps(p))
            return 0
        p["trained"] = trained_release(args.repo, args.base)
        # One sweep shard per GPU: with a single config the second GPU would get nothing.
        configs = grid_size(p["sweep"])
        if p["gpus"] == 1 and PLANS[args.base].get("gpus_after_7b") and configs > 1 and seven_b_passed(args.repo):
            p["gpus"] = 2
    print(json.dumps(p))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
