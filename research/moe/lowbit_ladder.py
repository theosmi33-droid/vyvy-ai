#!/usr/bin/env python3
"""The low-bit ladder of a trained MicroMoE: how much quality is left at 8, 4, 3, 2, 1.58 and 1 bit, for which part of the model (CPU).

Scopes (what is rounded; everything else stays at 16 bit):
  experts   the expert parts only (delta: the low-rank a and b of every expert; full: the expert MLPs) - small in this architecture
  shared    the dense feed-forward the delta experts share (the shared expert weights); none for full experts
  mlp       every feed-forward weight of the decoder layers, the experts included (the bulk of the model)
  attention the attention projections
  embed     the input embedding, which is also the output matrix (tied)
  router    the routers (small, sensitive)
  linear    all linear weights of the decoder layers (attention and feed-forward); embeddings, output head and routers stay at 16 bit
  all       every weight matrix of the model

Variants: every scheme of research/moe/lowbit.py per scope, plus a GEMQ-style GLOBAL mixed allocation over all experts at several average-bit budgets (importance = routing
share on the same questions times the quantisation error of each option) against the uniform scheme at the same budget. Router fine-tuning after quantisation (the second
idea of GEMQ) is not part of this run.

Every row carries accuracy with its Wilson interval, the effective bits of the rounded tensors WITH scales and masks, the bits of the whole model and its size in MB. Quality is
the route decision of the development set (a subsample, `--every`); speed is not measured (fake quantisation computes in float32).

    python research/moe/lowbit_ladder.py --base Qwen/Qwen2.5-0.5B-Instruct --micromoe DIR --every 4 --out out --exp EXP-140 --label NAME --run 1
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
for sub in ("", "runner", "tools", "training", "research/moe"):
    sys.path.insert(0, str(ROOT / sub) if sub else str(ROOT))

import lowbit  # noqa: E402

SCOPE_SCHEMES = {"experts": list(lowbit.SCHEMES), "shared": ["int8", "int4", "int3", "int2", "ternary", "binary", "int2_had", "ternary_had"],
                 "mlp": ["int8", "int4", "int3", "int2", "ternary", "binary", "int2_had", "ternary_had", "binary_had"],
                 "attention": ["int8", "int4", "int3", "ternary"], "embed": ["int8", "int4", "int3"], "router": ["int8", "int4"], "linear": ["int8", "int4", "int3", "ternary", "ternary_had"],
                 "all": ["int4", "int3", "ternary"]}
GEMQ_OPTIONS = ["int4", "int3", "int2", "ternary", "binary"]
GEMQ_BUDGETS = [4.0, 3.0, 2.0, 1.5]


def items_of(model, scope: str) -> list[dict]:
    """The tensors of a scope as items {name, param, index}: an expert-stacked parameter (delta kind) is split per expert."""
    out: list[dict] = []
    for name, p in model.named_parameters():
        if p.dim() < 2:
            continue
        in_layers, router = ".layers." in name, ".router." in name
        stacked = name.endswith(".a") or name.endswith(".b")
        is_expert = stacked or ".moe_experts." in name
        keep = {
            "experts": in_layers and is_expert,
            "shared": in_layers and ".mlp.dense." in name,  # the dense feed-forward the delta experts share (full experts have none)
            "mlp": in_layers and ".mlp." in name and not router,
            "attention": in_layers and ".self_attn." in name,
            "embed": "embed_tokens" in name or "lm_head" in name,  # the tied input embedding and output matrix are one tensor
            "router": in_layers and router,
            "linear": in_layers and not router and not stacked and (".mlp." in name or ".self_attn." in name),
            "all": True,
        }[scope]
        if scope == "linear" and (".mlp." in name):
            keep = in_layers and not router
        if not keep:
            continue
        if stacked:
            out += [{"name": f"{name}[{e}]", "param": p, "index": e, "weights": p[e].numel()} for e in range(p.shape[0])]
        else:
            out.append({"name": name, "param": p, "index": None, "weights": p.numel()})
    return out


def view(item):
    return item["param"].data if item["index"] is None else item["param"].data[item["index"]]


class Applied:
    """Quantise the given items with the given schemes and put the original values back on exit."""

    def __init__(self, items: list[dict], schemes: dict[str, str], group: int = 64) -> None:
        self.items, self.schemes, self.group, self.saved = items, schemes, group, []

    def __enter__(self):
        import torch

        with torch.no_grad():
            for it in self.items:
                t = view(it)
                self.saved.append((t, t.clone()))
                t.copy_(lowbit.fake_quant(t, self.schemes[it["name"]], group=self.group).to(t.dtype))
        return self

    def __exit__(self, *exc):
        import torch

        with torch.no_grad():
            for t, orig in self.saved:
                t.copy_(orig)
        return False


def model_size(model, items: list[dict], schemes: dict[str, str], group: int) -> dict:
    total = sum(p.numel() for p in model.parameters())
    q = sum(i["weights"] for i in items)
    bits_q = sum(lowbit.effective_bits(schemes[i["name"]], i["weights"], group=group) * i["weights"] for i in items)
    bits = bits_q + 16.0 * (total - q)
    return {"rounded_weights": q, "all_weights": total, "bits_of_rounded": round(bits_q / q, 4) if q else None, "bits_overall": round(bits / total, 4), "model_mb": round(bits / 8 / 1e6, 2)}


def run(base: str, micromoe_dir: Path, dev: Path, every: int, device: str = "cpu", group: int = 64, scopes: tuple[str, ...] = tuple(SCOPE_SCHEMES)) -> dict:
    import ablate
    import bench
    import micromoe
    import reference_infer as ri

    model, tok, state, cfg = ri.load_model(base, micromoe_dir=micromoe_dir, device=device, verify=False)  # verified by tools/research_import.py
    rows = ablate.dev_rows(dev, every)
    intents = tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))
    system = bench.PROMPTS[bench.prompt_for(base)]
    out: list[dict] = []

    def record(label: str, scope: str, items: list[dict], schemes: dict[str, str], extra: dict | None = None) -> dict:
        with Applied(items, schemes, group):
            m = ablate.measure(model, tok, rows, system, intents)
        row = {"variant": label, "scope": scope, **model_size(model, items, schemes, group), **m, **(extra or {})}
        out.append(row)
        print(json.dumps({k: row[k] for k in ("variant", "scope", "bits_of_rounded", "bits_overall", "model_mb", "accuracy", "n", "seconds")}), flush=True)
        return row

    state.clear_stats()
    state.collect = True
    reference = ablate.measure(model, tok, rows, system, intents)  # 16 bit, and the routing share of every expert on the same questions
    state.collect = False
    share = micromoe.routing_report(state)
    reference.update(variant="fp16_reference", scope="none", bits_overall=16.0, model_mb=round(sum(p.numel() for p in model.parameters()) * 2 / 1e6, 2))
    out.append(reference)
    print(json.dumps({"fp16_reference": {k: reference[k] for k in ("accuracy", "n", "seconds")}}), flush=True)
    for scope in scopes:
        items = items_of(model, scope)
        for scheme in SCOPE_SCHEMES[scope]:
            record(f"{scope}:{scheme}", scope, items, {i["name"]: scheme for i in items})
    # GEMQ-style global allocation over every expert (importance: routing share on these questions)
    exp_items = items_of(model, "experts")
    if exp_items:
        layer_of = {}
        for lay in micromoe.moe_modules(model):
            layer_of[lay.layer] = lay
        err = {}
        for it in exp_items:
            t = view(it)
            err[it["name"]] = {o: lowbit.relative_error(t, o, group=group) for o in GEMQ_OPTIONS}

        def importance(it):
            # the layer index sits in the parameter name (...layers.<n>.mlp...), the expert in the index or in moe_experts.<e>
            parts = it["name"].replace("[", ".").replace("]", "").split(".")
            layer = int(parts[parts.index("layers") + 1])
            e = it["index"] if it["index"] is not None else int(parts[parts.index("moe_experts") + 1])
            s = share.get(str(layer), {}).get("share", [])
            return (s[e] if e < len(s) else 0.0) * len(s)  # 1.0 = an average share

        for budget in GEMQ_BUDGETS:
            alloc = lowbit.allocate([{"name": i["name"], "weights": i["weights"], "error": err[i["name"]], "importance": importance(i) or 1e-3} for i in exp_items], GEMQ_OPTIONS, budget, group=group)
            record(f"experts:gemq@{budget}", "experts", exp_items, alloc["pick"], {"allocation": {"budget_bits": budget, "average_bits": alloc["average_bits"], "weighted_error": round(alloc["weighted_error"], 6),
                                                                                    "schemes": {o: sum(1 for v in alloc["pick"].values() if v == o) for o in GEMQ_OPTIONS}}})
    ref = reference["accuracy"]
    for r in out:
        r["points_vs_fp16"] = None if r is reference else round(100 * (r["accuracy"] - ref), 1)
        r["fp16_inside_interval"] = None if r is reference else r["interval_95"][0] <= ref <= r["interval_95"][1]
    return {"dev_questions": len(rows), "every": every, "group": group, "variants": out, "routing_share": share,
            "note": "fake quantisation: quality at a bit budget, not speed; effective bits count scales and masks; billm_like is not BiLLM (no Hessian, 1.08 bits not claimed); a variant whose interval contains the 16 bit value is not distinguishable from it on this many questions"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--micromoe", type=Path, required=True)
    p.add_argument("--dev", type=Path, default=ROOT / "data" / "holdout_dev_c2.json")
    p.add_argument("--every", type=int, default=5)
    p.add_argument("--group", type=int, default=64)
    p.add_argument("--scopes", default=",".join(SCOPE_SCHEMES))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-140")
    p.add_argument("--label", required=True)
    p.add_argument("--run", default="0")
    p.add_argument("--task", default="")
    a = p.parse_args(argv)
    t0 = time.perf_counter()
    result = run(a.base, a.micromoe, a.dev, a.every, group=a.group, scopes=tuple(a.scopes.split(",")))
    doc = {"experiment": a.exp, "label": a.label, "kind": "low-bit ladder of a trained MicroMoE on the development set (fake quantisation, CPU runner, a subsample); not an acceptance result",
           "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "task": a.task, "decision": None, "speed": None,
           "lowbit": {**result, "minutes": round((time.perf_counter() - t0) / 60, 1)}}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
