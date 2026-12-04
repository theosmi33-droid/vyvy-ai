#!/usr/bin/env python3
"""PyTorch reference inference of a trained MicroMoE (the mathematical reference every export and every native runtime is compared with).

Loads the pinned base model, attaches the saved router and expert weights (research/moe/micromoe.py `load`; the specification and checksums are verified first)
and answers questions. For every question it reports

  decision    the intent with the highest summed log-probability of its tokens after '{"intent": ' (distill.candidate_scores; the rule of the MicroMoE trainer), and the
              scores of the three best intents
  generation  greedy free generation of up to --max-new tokens after the same prompt (no grammar), to see the model's own output
  routing     the share of tokens per expert in every MoE layer for this question (how the router really chooses)
  timing      seconds for the decision and for the generation (CPU or GPU as given; no claim about a target machine)

    python research/moe/reference_infer.py --base Qwen/Qwen2.5-0.5B-Instruct --micromoe DIR --text "Was steht heute an?" [--text ...] [--file questions.txt] [--device cpu]

The output is one JSON object per question on stdout. Nothing is downloaded except the pinned base revision named in research/catalog/base_revisions.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "research" / "moe"))


def answer(model, tok, state, system: str, intents: tuple[str, ...], text: str, device, max_new: int) -> dict:
    import torch

    import distill

    state.reset()
    state.clear_stats()  # the routing shares are those of this question only
    state.collect = True
    t0 = time.perf_counter()
    with torch.no_grad():
        cb = distill.build_candidates(tok, system, text, intents)
        scores = distill.candidate_scores(model, cb, device).float().cpu()
    decision_s = time.perf_counter() - t0
    best = torch.topk(scores, 3)
    routing = {str(layer): [round(float(x), 3) for x in (counts / counts.sum()).tolist()]
               for layer, counts in state.counts.items() if float(counts.sum()) > 0}
    state.collect = False
    messages = [{"role": "system", "content": system}, {"role": "user", "content": f'Question: "{text}"'}]
    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True) + '{"intent": '
    enc = tok(prompt, return_tensors="pt", add_special_tokens=False).to(device)
    t1 = time.perf_counter()
    with torch.no_grad():
        out = model.generate(**enc, max_new_tokens=max_new, do_sample=False, pad_token_id=tok.pad_token_id or tok.eos_token_id)
    gen_s = time.perf_counter() - t1
    new = out[0, enc["input_ids"].shape[1]:]
    return {"text": text, "decision": intents[int(best.indices[0])], "top3": [{"intent": intents[int(i)], "score": round(float(v), 4)} for v, i in zip(best.values, best.indices)],
            "generation": '{"intent": ' + tok.decode(new, skip_special_tokens=True), "generated_tokens": int(new.shape[0]), "routing_share_per_expert": routing,
            "seconds_decision": round(decision_s, 3), "seconds_generation": round(gen_s, 3)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--micromoe", type=Path, required=True, help="directory written by upcycle_moe.py (weights, configuration, specification)")
    p.add_argument("--text", action="append", default=[])
    p.add_argument("--file", type=Path, help="one question per line")
    p.add_argument("--device", default="cpu")
    p.add_argument("--max-new", type=int, default=48)
    p.add_argument("--no-verify", action="store_true", help="skip the specification check (never for a file that did not come from this repository)")
    a = p.parse_args(argv)
    texts = list(a.text) + ([t for t in a.file.read_text(encoding="utf-8").splitlines() if t.strip()] if a.file else [])
    if not texts:
        raise SystemExit("no question: pass --text or --file")

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    import bench
    import micromoe
    import upcycle_moe

    if not a.no_verify:
        from vsae.model import spec

        spec.verify(a.micromoe)  # refuses pickle files, changed weights and wrong tensor shapes
    revision = upcycle_moe.pinned_revision(a.base)
    tok = AutoTokenizer.from_pretrained(a.base, revision=revision)
    model = AutoModelForCausalLM.from_pretrained(a.base, revision=revision, torch_dtype=torch.float32).eval()
    state, cfg = micromoe.load(model, a.micromoe)
    model.to(a.device)
    device = torch.device(a.device)
    intents = tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))
    system = bench.PROMPTS[bench.prompt_for(a.base)]
    print(json.dumps({"loaded": {"base": a.base, "revision": revision, "kind": cfg["kind"], "experts": cfg["experts"], "topk": cfg["topk"], "layers": cfg["layers"],
                                 "device": a.device, "torch": torch.__version__}}), flush=True)
    for text in texts:
        print(json.dumps(answer(model, tok, state, system, intents, text, device, a.max_new), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
