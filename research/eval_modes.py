#!/usr/bin/env python3
"""Same model, same questions, different decision rules: how much of a result belongs to the rule and not to the model? (cloud CPU task)

The benchmark's route decision is a greedy walk through the token tree of the 24 intent names (runner/bench.py `walk_route`): at each branch it takes the most likely next
token. The MicroMoE trainer scores each intent by the sum of the log-probabilities of its tokens and takes the largest. Both are reasonable, they are not the same decision,
and an intent whose name is split into more tokens is penalised by a sum and by nothing else. This script computes, for every question,

  trie      the benchmark's greedy walk (the number every earlier result file reports)
  sum       argmax over intents of the summed log-probability of the intent's tokens
  mean      the same divided by the number of tokens (removes the length penalty, adds a bias towards long names)

from one pass over the token tree (every node evaluated once, siblings after a cut-back of the cache), and reports accuracy per rule, how often the rules agree, and
accuracy by the token length of the right answer. Attention-only models only (the cut-back is not possible for a recurrent memory).

    python research/eval_modes.py --model m.gguf --data data/devset_c2_v2.json --sample 120 --label NAME --out out --exp EXP-101 --run 1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))

import bench  # noqa: E402


def log_softmax_row(llama_cpp, llm):
    import numpy as np

    ptr = llama_cpp.llama_get_logits_ith(llm.ctx, -1)
    row = np.ctypeslib.as_array(ptr, shape=(llm.n_vocab(),)).astype("float64")
    top = row.max()
    return row - top - math.log(float(np.exp(row - top).sum()))


def tree_scores(llama_cpp, llm, shared: list[int], cands: dict[str, list[int]]) -> dict[str, float]:
    """Summed log-probability of every candidate's tokens after `shared` (the prompt), each tree node evaluated once."""
    n0 = len(shared)
    llm.n_tokens = 0
    llm.eval(shared)
    scores: dict[str, float] = {}

    def visit(names: list[str], depth: int, acc: float, row) -> None:
        groups: dict[int, list[str]] = defaultdict(list)
        for name in names:
            groups[cands[name][depth]].append(name)
        for tok, group in groups.items():
            lp = acc + float(row[tok])
            done = [g for g in group if len(cands[g]) == depth + 1]
            for g in done:
                scores[g] = lp
            rest = [g for g in group if len(cands[g]) > depth + 1]
            if rest:
                llm.n_tokens = n0 + depth
                llm.eval([tok])
                visit(rest, depth + 1, lp, log_softmax_row(llama_cpp, llm))
                # the sibling branches start from the state after the first `n0 + depth` tokens: set back by the next loop pass

    visit(list(cands), 0, 0.0, log_softmax_row(llama_cpp, llm))
    return scores


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--sample", type=int, default=0)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--ctx", type=int, default=1024)
    p.add_argument("--label", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-101")
    p.add_argument("--run", default="0")
    a = p.parse_args(argv)

    items = json.loads(a.data.read_text(encoding="utf-8"))["items"]
    items = bench.sample_items(items, a.sample)
    grammar = bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")
    intents = bench.grammar_intents(grammar)
    system = bench.PROMPTS[bench.prompt_for(a.label)]
    llama_cpp, llm, fmt = bench._chat_llm(a.model, a.threads, a.ctx, "route", None)
    if bench_recurrent(llama_cpp, llm):
        raise SystemExit("recurrent or hybrid memory: the cut-back this script needs is not possible")

    def tokenize(text: str) -> list[int]:
        return llm.tokenize(text.encode("utf-8"), special=True)

    rows = []
    started = time.perf_counter()
    for item in items:
        prompt = fmt(messages=[{"role": "system", "content": system}, {"role": "user", "content": f'Question: "{item["text"]}"'}]).prompt
        shared, cands = bench.route_candidates(tokenize, prompt, intents)
        scores = tree_scores(llama_cpp, llm, shared, cands)
        by_sum = max(scores, key=scores.get)
        by_mean = max(scores, key=lambda i: scores[i] / len(cands[i]))
        llm.n_tokens = 0
        logit = bench._eval_cached(llama_cpp, llm, shared)

        def eval_more(toks):
            llm.eval(toks)
            ptr = llama_cpp.llama_get_logits_ith(llm.ctx, -1)
            return lambda t: float(ptr[t])

        trie, _conf, _passes, _tokens = bench.walk_route(cands, logit, eval_more)
        rows.append({"id": item["id"], "expected": item["expected_intent"], "trie": trie, "sum": by_sum, "mean": by_mean, "length": len(cands[item["expected_intent"]]) if item["expected_intent"] in cands else None})
    n = len(rows)
    rules = ("trie", "sum", "mean")
    acc = {r: round(sum(x[r] == x["expected"] for x in rows) / n, 4) for r in rules}
    agree = {f"{a_}={b_}": round(sum(x[a_] == x[b_] for x in rows) / n, 4) for i, a_ in enumerate(rules) for b_ in rules[i + 1:]}
    by_len: dict[int, dict] = {}
    for x in rows:
        if x["length"] is None:
            continue
        d = by_len.setdefault(x["length"], {"n": 0, **{r: 0 for r in rules}})
        d["n"] += 1
        for r in rules:
            d[r] += x[r] == x["expected"]
    doc = {"experiment": a.exp, "label": a.label, "kind": "decision rules compared on one model and one question set (cloud runner)", "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "workflow_run": a.run, "data_sha256": hashlib.sha256(a.data.read_bytes()).hexdigest(), "n": n, "model_file": a.model.name, "llama_cpp_python": getattr(llama_cpp, "__version__", None),
           "accuracy": acc, "agreement": agree, "by_expected_token_length": {str(k): {"n": v["n"], **{r: round(v[r] / v["n"], 3) for r in rules}} for k, v in sorted(by_len.items())},
           "seconds": round(time.perf_counter() - started, 1), "note": "the trie rule is the one every earlier result file reports; sum and mean are the alternatives discussed in research/ROADMAP.md",
           "predictions": [{k: x[k] for k in ("id", "expected", "trie", "sum", "mean")} for x in rows]}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: doc[k] for k in ("n", "accuracy", "agreement", "by_expected_token_length", "seconds")}, indent=1))
    return 0


def bench_recurrent(llama_cpp, llm) -> bool:
    for name in ("llama_model_is_recurrent", "llama_model_is_hybrid"):
        probe = getattr(llama_cpp, name, None)
        if probe is not None and probe(llm._model.model):
            return True
    return str(llm.metadata.get("general.architecture", "")).startswith(("mamba", "rwkv", "qwen3next", "qwen35", "jamba", "falcon-h1", "granitehybrid", "lfm2"))


if __name__ == "__main__":
    sys.exit(main())
