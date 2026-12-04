#!/usr/bin/env python3
"""Does stock llama.cpp compute what PyTorch computes for an exported MicroMoE? (cloud CPU task, EXP-007)

A tiny random Qwen2-layout decoder gets experts (full and delta, on all layers and on every other layer), the experts are made different
from each other, the model is written with research/moe/export_gguf.py and loaded by llama-cpp-python. The logits of every position of a few
random token sequences are compared with PyTorch. Nothing about language ability is measured; the question is the arithmetic of the file.

Reported per case: whether the file loads (and the error text if not), the largest absolute difference of the logits, the same relative
to the largest logit, and whether the arg-max token agrees at every position.

    python research/moe/gguf_parity.py --out out --exp EXP-007 --label micromoe-gguf-parity --run 1
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import export_gguf  # noqa: E402
import micromoe  # noqa: E402
import micromoe_selftest as st  # noqa: E402

CASES = [("full", "all"), ("delta", "all"), ("delta", "even"), ("full", "even")]
EXPERTS, TOPK = 4, 2
CLEAR_GAP = 1e-2


def build(kind: str, layers: str):
    model = st.tiny(21)
    micromoe.attach(model, layers=layers, experts=EXPERTS, topk=TOPK, kind=kind, rank=8, jitter=0.0, seed=5)
    g = torch.Generator().manual_seed(13)
    with torch.no_grad():
        for layer in micromoe.moe_modules(model):
            layer.router.weight.copy_(torch.randn(layer.router.weight.shape, generator=g) * 0.5)  # a router that really chooses
            if kind == "full":
                for prm in layer.moe_experts.parameters():
                    prm.add_(torch.randn(prm.shape, generator=g) * 0.05)
            else:
                layer.b.copy_(torch.randn(layer.b.shape, generator=g) * 0.05)
    return model.eval()


def run_case(kind: str, layers: str, tmp: Path) -> dict:
    out: dict = {"case": f"{kind}-{layers}"}
    model = build(kind, layers)
    path = tmp / f"{kind}-{layers}.gguf"
    try:
        out["export"] = export_gguf.export(model, path, experts=EXPERTS, topk=TOPK)
    except Exception as exc:  # noqa: BLE001  (the reason is the result)
        out.update(exported=False, error=f"export: {type(exc).__name__}: {str(exc)[:300]}")
        return out
    out["exported"] = True
    try:
        from llama_cpp import Llama

        llm = Llama(model_path=str(path), n_ctx=64, n_batch=64, n_threads=2, logits_all=True, seed=0, verbose=False)
    except Exception as exc:  # noqa: BLE001
        out.update(loads=False, error=f"load: {type(exc).__name__}: {str(exc)[:300]}")
        return out
    out["loads"] = True
    worst_abs = worst_rel = 0.0
    argmax_ok = True
    g = torch.Generator().manual_seed(2)
    for _ in range(3):
        ids = torch.randint(4, st.VOCAB, (12,), generator=g).tolist()
        with torch.no_grad():
            want = model(input_ids=torch.tensor([ids])).logits[0].float().numpy()
        llm.reset()
        llm.eval(ids)
        got = llm.scores[: len(ids)].astype("float32")
        diff = abs(got - want)
        worst_abs = max(worst_abs, float(diff.max()))
        worst_rel = max(worst_rel, float(diff.max() / (abs(want).max() + 1e-9)))
        argmax_ok = argmax_ok and bool((got.argmax(-1) == want.argmax(-1)).all())
    greedy = greedy_generation(model, llm, [int(t) for t in torch.randint(4, st.VOCAB, (6,), generator=g).tolist()], steps=10)
    out.update(max_abs_diff=worst_abs, max_rel_diff=worst_rel, argmax_agrees=argmax_ok, greedy_generation=greedy,
               pass_={"loads": True, "logits_agree": worst_rel < 1e-3, "argmax_agrees": argmax_ok, "greedy_generation_agrees": greedy["clear_decisions_agree"]})
    return out


def greedy_generation(model, llm, prompt: list[int], steps: int) -> dict:
    """Ten tokens of greedy generation, PyTorch (full forward each step) against llama.cpp (one token at a time on its cache), same prompt.
    A step where PyTorch's best and second-best logit differ by less than CLEAR_GAP is a near tie that float noise may flip; it is reported, not judged."""
    seq = list(prompt)
    llm.reset()
    llm.eval(seq)
    ref, got, clear, flips, near_ties = [], [], 0, 0, 0
    for _ in range(steps):
        with torch.no_grad():
            logits = model(input_ids=torch.tensor([seq])).logits[0, -1].float()
        top2 = torch.topk(logits, 2)
        want = int(top2.indices[0])
        gap = float(top2.values[0] - top2.values[1])
        have = int(llm.scores[llm.n_tokens - 1].argmax())
        ref.append(want)
        got.append(have)
        if gap >= CLEAR_GAP:
            clear += 1
            flips += want != have
        else:
            near_ties += 1
        seq.append(want)  # follow PyTorch's path in both so one flip cannot hide the next steps
        llm.eval([want])
    return {"steps": steps, "pytorch": ref, "llama_cpp": got, "clear_steps": clear, "near_ties": near_ties, "flips_on_clear_steps": int(flips),
            "clear_decisions_agree": flips == 0, "clear_gap": CLEAR_GAP}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-007")
    p.add_argument("--label", default="micromoe-gguf-parity")
    p.add_argument("--run", default="0")
    a = p.parse_args(argv)
    try:
        from importlib.metadata import version

        runtime = version("llama-cpp-python")
    except Exception:  # noqa: BLE001
        runtime = None
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for kind, layers in CASES:
            print(f"[{kind}/{layers}] start", flush=True)
            results.append(run_case(kind, layers, Path(tmp)))
            print(json.dumps({k: v for k, v in results[-1].items() if k != "export"}), flush=True)
    ok = all(r.get("pass_", {}).get("logits_agree") and r["pass_"]["argmax_agrees"] and r["pass_"].get("greedy_generation_agrees", False) for r in results)
    doc = {"experiment": a.exp, "label": a.label, "kind": "stock llama.cpp against PyTorch on an exported tiny random MicroMoE (CPU); no language measurement",
           "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "decision": None, "speed": None,
           "llama_cpp_python": runtime, "torch": torch.__version__, "all_passed": ok, "cases": results}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print("ALL PASSED" if ok else "SOME CASES FAILED", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
