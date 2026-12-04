#!/usr/bin/env python3
"""Self-test of the MicroMoE code on a tiny random decoder (CPU, runs in the cloud on a hosted runner, EXP-007).

It proves the properties the trainer relies on, for both expert kinds, before any GPU minute is spent:
  preserve   attaching experts changes no output (gates sum to 1, equal experts / zero deltas)
  routing    exactly top-k distinct experts per token, gates sum to 1, load-balance loss >= 1
  grads      router and expert weights receive gradients; the frozen base receives none
  learn      the shared training loop lowers the loss on a toy task
  frozen     the base weights are bit-identical after training
  roundtrip  save and load give the same logits
No measurement of language ability is claimed: the model is random and the task is a toy.

    python research/moe/micromoe_selftest.py --out out --exp EXP-007 --label micromoe-selftest --run 123
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "research" / "moe"))
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "training"))

import torch  # noqa: E402
from transformers import Qwen2Config, Qwen2ForCausalLM  # noqa: E402

import micromoe  # noqa: E402
import upcycle_moe  # noqa: E402

VOCAB, SEQ = 100, 8


def tiny(seed: int) -> Qwen2ForCausalLM:
    torch.manual_seed(seed)
    cfg = Qwen2Config(vocab_size=VOCAB + 28, hidden_size=64, intermediate_size=128, num_hidden_layers=4, num_attention_heads=4,
                      num_key_value_heads=2, max_position_embeddings=64, tie_word_embeddings=False)
    return Qwen2ForCausalLM(cfg).float().eval()


def toy_rows(n: int, seed: int) -> list[dict]:
    """Predict (last token + 7) % VOCAB: needs only the residual stream of the last position, so a mixture of MLPs can learn it."""
    g = torch.Generator().manual_seed(seed)
    rows = []
    for _ in range(n):
        ids = torch.randint(0, VOCAB, (SEQ,), generator=g).tolist()
        y = (ids[-1] + 7) % VOCAB
        rows.append({"input_ids": ids + [y], "labels": [-100] * SEQ + [y]})
    return rows


def collate(batch: list[dict]) -> dict:
    return {"input_ids": torch.tensor([b["input_ids"] for b in batch]), "labels": torch.tensor([b["labels"] for b in batch]),
            "attention_mask": torch.ones(len(batch), SEQ + 1, dtype=torch.long)}


def frozen_hash(model) -> str:
    h = hashlib.sha256()
    for n, p in sorted(model.named_parameters()):
        if not p.requires_grad:
            h.update(n.encode())
            h.update(p.detach().numpy().tobytes())
    return h.hexdigest()


def check_kind(kind: str) -> dict:
    out: dict = {"kind": kind}
    model = tiny(1)
    probe = torch.randint(0, VOCAB, (3, SEQ))
    with torch.no_grad():
        before = model(input_ids=probe).logits.clone()
    state, cfg = micromoe.attach(model, layers="all", experts=4, topk=2, kind=kind, rank=8, jitter=0.0, seed=3)
    with torch.no_grad():
        after = model(input_ids=probe).logits
    out["preserve_max_abs_diff"] = float((before - after).abs().max())

    # routing properties on the first MoE layer
    layer = micromoe.moe_modules(model)[0]
    flat = torch.randn(50, 64)
    with torch.no_grad():
        probs, topi, gates = layer.route(flat)
    out["topk_distinct"] = bool(all(len(set(r.tolist())) == 2 for r in topi))
    out["gates_sum_max_err"] = float((gates.sum(-1) - 1).abs().max())
    state.reset()
    model(input_ids=probe)
    out["aux_loss"] = round(float(micromoe.aux_loss(state).detach()), 4)

    # gradients: only the MoE parts train
    model.train()
    state.reset()
    rows = toy_rows(16, 5)
    batch = collate(rows)
    loss = model(**batch).loss
    (loss + 0.01 * micromoe.aux_loss(state)).backward()
    grads = {n: (p.grad.norm().item() if p.grad is not None else 0.0) for n, p in model.named_parameters()}
    router_g = max(v for n, v in grads.items() if ".router." in n)
    is_expert = (lambda n: n.endswith(".b")) if kind == "delta" else (lambda n: ".moe_experts." in n)  # noqa: E731
    expert_g = max(v for n, v in grads.items() if is_expert(n))
    base_g = max((v for n, v in grads.items() if ".router." not in n and ".moe_experts." not in n and not n.endswith((".a", ".b"))), default=0.0)
    out.update(router_grad=round(router_g, 6), expert_grad=round(expert_g, 6), base_grad=base_g)
    model.zero_grad(set_to_none=True)

    # learning with the shared loop
    frozen_before = frozen_hash(model)
    train, held = toy_rows(384, 6), toy_rows(64, 7)
    initial = upcycle_moe.eval_loss(model, state, torch.utils.data.DataLoader(held, batch_size=32, collate_fn=collate), torch.device("cpu"))
    result = upcycle_moe.run_training(model, state, train, held, collator=collate, device=torch.device("cpu"), epochs=10, batch=16, accum=1,
                                      lr=1e-2 if kind == "delta" else 1e-3, router_lr=3e-3, aux=0.01, seed=0, log=lambda *a, **k: None)
    final = upcycle_moe.eval_loss(model, state, torch.utils.data.DataLoader(held, batch_size=32, collate_fn=collate), torch.device("cpu"))
    out.update(loss_initial=round(initial, 4), loss_final=round(final, 4), epochs_run=len(result["history"]),
               frozen_unchanged=frozen_hash(model) == frozen_before)

    # routing statistics after training
    model.eval()
    state.clear_stats()
    state.collect = True
    with torch.no_grad():
        model(input_ids=probe, attention_mask=torch.ones_like(probe))
    state.collect = False
    rep = micromoe.routing_report(state)
    out["routing"] = {k: {"share": v["share"], "entropy_ratio": v["entropy_ratio"], "dead": v["dead_experts"]} for k, v in rep.items()}
    out["shares_sum_to_one"] = bool(all(abs(sum(v["share"]) - 1) < 0.01 for v in rep.values()))
    out["parameters"] = micromoe.param_report(model)

    # save / load
    with torch.no_grad():
        trained = model(input_ids=probe).logits.clone()
    with tempfile.TemporaryDirectory() as tmp:
        saved = micromoe.save(model, cfg, Path(tmp), {"model": "tiny-random", "revision": "none"})
        fresh = tiny(1)
        micromoe.load(fresh, Path(tmp))
        fresh.eval()
        with torch.no_grad():
            again = fresh(input_ids=probe).logits
    out["roundtrip_max_abs_diff"] = float((trained - again).abs().max())
    out["saved_bytes"] = saved["bytes"]

    out["pass"] = {
        "preserve": out["preserve_max_abs_diff"] < 1e-4,
        "routing": out["topk_distinct"] and out["gates_sum_max_err"] < 1e-5 and out["aux_loss"] >= 0.999,
        "grads": router_g > 0 and expert_g > 0 and base_g == 0.0,
        "learn": final < 0.85 * initial,
        "frozen": out["frozen_unchanged"],
        "roundtrip": out["roundtrip_max_abs_diff"] < 1e-5,
        "stats": out["shares_sum_to_one"],
    }
    return out


def check_distillation() -> dict:
    """The distillation score is the benchmark's route decision, and the KD loss can be trained down (real tokenizer, tiny random model)."""
    import bench
    import distill
    import train_lora as tl
    from transformers import AutoTokenizer

    pins = json.loads((ROOT / "research" / "catalog" / "base_revisions.json").read_text(encoding="utf-8"))["base"]
    tok = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-0.5B-Instruct", revision=pins["Qwen/Qwen2.5-0.5B-Instruct"])
    intents = bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8"))
    system = "Du bist ein Router für Büroanfragen."  # short on purpose: 24 candidates x the full prompt x a 152k vocabulary would need gigabytes on a CPU runner
    texts = ["Was steht heute an?", "Lege einen Termin morgen um zehn an.", "Welche Aufgaben sind überfällig?", "Starte den Timer.",
             "Habe ich neue E-Mails?", "Suche im Web nach Heizkosten."]
    torch.manual_seed(2)
    cfg = Qwen2Config(vocab_size=151936, hidden_size=64, intermediate_size=128, num_hidden_layers=2, num_attention_heads=4,
                      num_key_value_heads=2, max_position_embeddings=1024, tie_word_embeddings=False)
    model = Qwen2ForCausalLM(cfg).float().eval()
    device = torch.device("cpu")
    out: dict = {"kind": "distillation", "intents": len(intents)}
    with torch.no_grad():
        preds = [max(range(len(intents)), key=lambda j: float(sc[j])) for sc in
                 (distill.candidate_scores(model, distill.build_candidates(tok, system, t, intents), device) for t in texts)]
    right = [{"text": t, "answer": json.dumps({"intent": intents[i]})} for t, i in zip(texts, preds)]
    wrong = [{"text": t, "answer": json.dumps({"intent": intents[(i + 1) % len(intents)]})} for t, i in zip(texts, preds)]
    out["benchmark_decision_agrees"] = tl.validation_accuracy(model, tok, right, system, intents) == 1.0 and tl.validation_accuracy(model, tok, wrong, system, intents) == 0.0

    rows = [{"text": t, "answer": json.dumps({"intent": intents[i]})} for t, i in zip(texts, preds)]
    g = torch.Generator().manual_seed(4)
    teacher = {"items": [{"key": distill.sentence_key(t), "scores": (torch.randn(len(intents), generator=g) * 3).tolist()} for t in texts]}
    state, _ = micromoe.attach(model, layers="all", experts=4, topk=2, kind="delta", rank=8, seed=1)
    kd = distill.KD(tok, system, intents, rows, teacher, temp=2.0, per_step=3, seed=0)
    params = list(micromoe.trainable(model).values())
    opt = torch.optim.AdamW(params, lr=5e-3)
    model.train()
    first = last = None
    for step in range(40):
        state.reset()
        loss = kd.loss(model, device)
        loss.backward()
        opt.step()
        opt.zero_grad(set_to_none=True)
        first = float(loss) if first is None else first
        last = float(loss)
    out.update(kd_first=round(first, 4), kd_last=round(last, 4))
    out["pass"] = {"decision_matches_benchmark": out["benchmark_decision_agrees"], "kd_loss_falls": last < 0.6 * first}
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-007")
    p.add_argument("--label", default="micromoe-selftest")
    p.add_argument("--run", default="0")
    a = p.parse_args(argv)
    kinds = [check_kind(k) for k in micromoe.KINDS] + [check_distillation()]
    ok = all(all(k["pass"].values()) for k in kinds)
    doc = {"experiment": a.exp, "label": a.label, "kind": "self-test of the MicroMoE code on a tiny random decoder (CPU); no language measurement",
           "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run, "decision": None, "speed": None,
           "torch": torch.__version__, "all_passed": ok, "checks": kinds}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{a.exp}_{a.label}_{a.run}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k["kind"]: k["pass"] for k in kinds}, indent=1))
    for k in kinds:
        print(k["kind"], {x: v for x, v in k.items() if isinstance(v, (int, float, bool)) and x != "pass"})
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
