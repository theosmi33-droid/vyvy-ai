#!/usr/bin/env python3
"""PyTorch reference inference of a trained MicroMoE (the mathematical reference every export and every native runtime is compared with).

Loads the pinned base model, attaches the saved router and expert weights (research/moe/micromoe.py `load`; the specification and checksums are verified first)
and answers questions. For every question it reports

  decision    the intent with the highest summed log-probability of its tokens after '{"intent": ' (distill.candidate_scores; the rule of the MicroMoE trainer), and the
              scores of the three best intents
  generation  greedy free generation of up to --max-new tokens after the same prompt (no grammar), to see the model's own output
  routing     the share of tokens per expert in every MoE layer for this question (how the router really chooses)
  free        a free German answer to the same question (chat template, no grammar, no JSON prefix; greedy) with its tokens per second
  timing      seconds for the decision and for the generation (CPU or GPU as given; no claim about a target machine)

A trained LoRA adapter (PEFT) is answered the same way (--adapter DIR instead of --micromoe DIR); it has no routing, so that field is empty.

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


FREE_SYSTEM = ("Du bist ein sachlicher Assistent für das deutsche Büro. Antworte kurz und auf Deutsch. Du hast keinen Zugriff auf Kalender, Aufgaben oder "
               "Postfach; erfinde keine Daten, sondern sage, was du dafür bräuchtest.")


def free_answer(model, tok, text: str, device, max_new: int) -> dict:
    """A free German answer: the model's own words, no grammar. Greedy, so the same question gives the same text."""
    import torch

    messages = [{"role": "system", "content": FREE_SYSTEM}, {"role": "user", "content": text}]
    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    enc = tok(prompt, return_tensors="pt", add_special_tokens=False).to(device)
    t0 = time.perf_counter()
    with torch.no_grad():
        out = model.generate(**enc, max_new_tokens=max_new, do_sample=False, pad_token_id=tok.pad_token_id or tok.eos_token_id)
    seconds = time.perf_counter() - t0
    new = out[0, enc["input_ids"].shape[1]:]
    return {"text": tok.decode(new, skip_special_tokens=True).strip(), "tokens": int(new.shape[0]), "seconds": round(seconds, 3),
            "tokens_per_second": round(int(new.shape[0]) / seconds, 2) if seconds > 0 else None}


def answer(model, tok, state, system: str, intents: tuple[str, ...], text: str, device, max_new: int, free_new: int = 0) -> dict:
    import torch

    import distill

    if state is not None:
        state.reset()
        state.clear_stats()  # the routing shares are those of this question only
        state.collect = True
    t0 = time.perf_counter()
    with torch.no_grad():
        cb = distill.build_candidates(tok, system, text, intents)
        scores = distill.candidate_scores(model, cb, device).float().cpu()
    decision_s = time.perf_counter() - t0
    best = torch.topk(scores, 3)
    routing = {}
    if state is not None:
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
    free = free_answer(model, tok, text, device, free_new) if free_new > 0 else None
    return {"text": text, "free_answer": free, "decision": intents[int(best.indices[0])], "top3": [{"intent": intents[int(i)], "score": round(float(v), 4)} for v, i in zip(best.values, best.indices)],
            "generation": '{"intent": ' + tok.decode(new, skip_special_tokens=True), "generated_tokens": int(new.shape[0]), "routing_share_per_expert": routing,
            "seconds_decision": round(decision_s, 3), "seconds_generation": round(gen_s, 3)}


def load_model(base: str, *, micromoe_dir: Path | None = None, adapter_dir: Path | None = None, device: str = "cpu", verify: bool = True):
    """(model, tokenizer, state or None, config or None). The base is the pinned revision of research/catalog/base_revisions.json; nothing else is downloaded."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    import micromoe
    import upcycle_moe

    revision = upcycle_moe.pinned_revision(base)
    tok = AutoTokenizer.from_pretrained(base, revision=revision)
    model = AutoModelForCausalLM.from_pretrained(base, revision=revision, torch_dtype=torch.float32).eval()
    state = cfg = None
    if micromoe_dir is not None:
        if verify:
            from vsae.model import spec

            spec.verify(micromoe_dir)  # refuses pickle files, changed weights and wrong tensor shapes
        state, cfg = micromoe.load(model, micromoe_dir)
    elif adapter_dir is not None:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, str(adapter_dir)).eval()
    return model.to(device), tok, state, cfg


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--micromoe", type=Path, help="directory written by upcycle_moe.py (weights, configuration, specification)")
    p.add_argument("--adapter", type=Path, help="PEFT adapter directory written by training/train_lora.py (instead of --micromoe)")
    p.add_argument("--free-new", type=int, default=64, help="tokens of the free German answer (0 = none)")
    p.add_argument("--text", action="append", default=[])
    p.add_argument("--file", type=Path, help="one question per line")
    p.add_argument("--device", default="cpu")
    p.add_argument("--max-new", type=int, default=48)
    p.add_argument("--no-verify", action="store_true", help="skip the specification check (never for a file that did not come from this repository)")
    a = p.parse_args(argv)
    texts = list(a.text) + ([t for t in a.file.read_text(encoding="utf-8").splitlines() if t.strip()] if a.file else [])
    if not texts:
        raise SystemExit("no question: pass --text or --file")

    if a.micromoe and a.adapter:
        raise SystemExit("name at most one of --micromoe and --adapter (neither: the untrained base)")
    import torch

    import bench

    model, tok, state, cfg = load_model(a.base, micromoe_dir=a.micromoe, adapter_dir=a.adapter, device=a.device, verify=not a.no_verify)
    device = torch.device(a.device)
    intents = tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))
    system = bench.PROMPTS[bench.prompt_for(a.base)]
    loaded = {"base": a.base, "device": a.device, "torch": torch.__version__}
    if cfg:
        loaded.update(kind=cfg["kind"], experts=cfg["experts"], topk=cfg["topk"], layers=cfg["layers"])
    else:
        loaded.update(kind="lora" if a.adapter else "base")
    print(json.dumps({"loaded": loaded}), flush=True)
    for text in texts:
        print(json.dumps(answer(model, tok, state, system, intents, text, device, a.max_new, a.free_new), ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
