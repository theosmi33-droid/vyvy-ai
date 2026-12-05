#!/usr/bin/env python3
"""Self-test of the MicroMoE code on a tiny random decoder (CPU, runs in the cloud on a hosted runner, EXP-007).

It proves the properties the trainer relies on, for both expert kinds, before any GPU minute is spent:
  preserve   attaching experts changes no output (gates sum to 1, equal experts / zero deltas)
  routing    exactly top-k distinct experts per token, gates sum to 1, load-balance loss >= 1
  grads      router and expert weights receive gradients; the frozen base receives none
  learn      the shared training loop lowers the loss on a toy task
  frozen     the base weights are bit-identical after training
  roundtrip  save and load give the same logits
  reference  the layer output equals an explicit per-token computation with the renormalised top-k gates (weighting is right)
  sparse     matmul FLOPs grow with top-k and do not grow with the number of experts (dispatch is sparse, not "all experts then mask")
  collapse   the load-balance loss is higher for a collapsed router than for a balanced one, and training it lowers it
  seeds      same seed gives the same experts and the same training result
  stability  no NaN or infinity for large activations; bf16 forward is tried and reported, not required
  leanloss   the memory-lean loss (research/moe/lean_loss.py) equals the reference loss and its gradients
  profile    (stage "profile") matmul calls counted by the profiler follow the experts that got tokens, unused experts are never called, share of routing and dispatch
Every check prints its progress (with the memory of the process) before and after, and the result file is rewritten after each check,
so a run that is aborted by the runner still leaves evidence of where it stopped.
No measurement of language ability is claimed: the model is random and the task is a toy.

    python research/moe/micromoe_selftest.py --out out --exp EXP-007 --label micromoe-selftest --run 123
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))  # vsae.runtime.delta_moe (check_native)
sys.path.insert(0, str(ROOT / "research" / "moe"))
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "training"))

import torch  # noqa: E402
from transformers import Qwen2Config, Qwen2ForCausalLM  # noqa: E402

import lean_loss  # noqa: E402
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
    kd_all = distill.KD(tok, system, intents, rows, teacher, temp=2.0, per_step=len(rows), seed=0)  # every text in every evaluation: no batch noise

    def fixed_loss() -> float:
        model.eval()
        with torch.no_grad():
            state.reset()
            return float(kd_all.loss(model, device))

    params = list(micromoe.trainable(model).values())
    opt = torch.optim.AdamW(params, lr=5e-3)
    before = fixed_loss()
    model.train()
    steps = []
    for _ in range(40):
        state.reset()
        loss = kd.loss(model, device)
        loss.backward()
        opt.step()
        opt.zero_grad(set_to_none=True)
        steps.append(float(loss))
    after = fixed_loss()
    out.update(kd_fixed_before=round(before, 4), kd_fixed_after=round(after, 4), kd_batch_first=round(steps[0], 4), kd_batch_last=round(steps[-1], 4))
    # the two batch losses come from different random subsets of three texts and only illustrate; the verdict is the fixed-set loss
    out["pass"] = {"decision_matches_benchmark": out["benchmark_decision_agrees"], "kd_loss_falls": after < 0.75 * before}
    return out


def memory_mb() -> dict:
    """Resident and peak resident memory of this process (Linux /proc), in MB; empty where /proc is not available."""
    out = {}
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith(("VmRSS:", "VmHWM:")):
                out[line.split(":")[0]] = round(int(line.split()[1]) / 1024)
    except OSError:
        pass
    return out


def machine_memory_mb() -> dict:
    try:
        lines = Path("/proc/meminfo").read_text().splitlines()
        return {ln.split(":")[0]: int(ln.split()[1]) // 1024 for ln in lines if ln.startswith(("MemTotal:", "MemAvailable:"))}
    except OSError:
        return {}


def attached(kind: str, *, seed: int = 1, experts: int = 4, topk: int = 2, layers: str = "all", jitter: float = 0.0):
    model = tiny(seed)
    state, cfg = micromoe.attach(model, layers=layers, experts=experts, topk=topk, kind=kind, rank=8, jitter=jitter, seed=seed + 2)
    return model, state, cfg


def check_reference(kind: str) -> dict:
    """The layer's output against an explicit per-token loop: for every token, the sum over its top-k experts of gate x expert output."""
    model, _state, _ = attached(kind, seed=11)
    layer = micromoe.moe_modules(model)[1]
    g = torch.Generator().manual_seed(9)
    with torch.no_grad():
        if kind == "full":
            for prm in layer.moe_experts.parameters():
                prm.add_(torch.randn(prm.shape, generator=g) * 0.05)
        else:
            layer.b.copy_(torch.randn(layer.b.shape, generator=g) * 0.05)
        x = torch.randn(2, 5, 64, generator=g)
        got = layer(x).reshape(-1, 64)
        flat = x.reshape(-1, 64)
        _probs, topi, gates = layer.route(flat)
        ref = torch.zeros_like(got)
        for t in range(flat.shape[0]):
            row = flat[t:t + 1]
            if kind == "delta":
                ref[t] += layer.dense(row)[0]
            for slot in range(layer.topk):
                e, w = int(topi[t, slot]), gates[t, slot]
                if kind == "full":
                    y = layer.moe_experts[e](row)[0]
                else:
                    d = layer.dense
                    h = d.act_fn(d.gate_proj(row)) * d.up_proj(row)
                    y = ((h.float() @ layer.a[e]) @ layer.b[e])[0]
                ref[t] += w * y
    diff = float((got - ref).abs().max())
    spread = float((gates.max(-1).values - gates.min(-1).values).mean())
    return {"kind": f"{kind}:reference", "max_abs_diff": diff, "mean_gate_spread": round(spread, 4), "pass": {"matches_explicit_topk_sum": diff < 1e-5}}


def check_sparse(kind: str) -> dict:
    """Matmul FLOPs of a forward pass for different expert counts and top-k. A sparse dispatch costs c + k x per-expert, whatever the expert count."""
    from torch.utils.flop_counter import FlopCounterMode

    ids = torch.randint(0, VOCAB, (2, SEQ), generator=torch.Generator().manual_seed(3))

    def flops(experts: int, topk: int) -> int:
        model, _s, _c = attached(kind, experts=experts, topk=topk)
        with torch.no_grad(), FlopCounterMode(display=False) as counter:
            model(input_ids=ids)
        return int(counter.get_total_flops())

    f81, f82, f84, f88, f22 = flops(8, 1), flops(8, 2), flops(8, 4), flops(8, 8), flops(2, 2)
    step1, step2 = f82 - f81, f84 - f82
    linear = step1 > 0 and abs(step2 / step1 - 2.0) < 0.02 and abs((f88 - f84) / step1 - 4.0) < 0.04
    independent_of_experts = abs(f82 - f22) / f82 < 0.02
    return {"kind": f"{kind}:sparse", "flops_e8_k1": f81, "flops_e8_k2": f82, "flops_e8_k4": f84, "flops_e8_k8": f88, "flops_e2_k2": f22,
            "per_expert_slot_flops": step1, "expert_work_k2_vs_all_8": 0.25 if linear else None,
            "note": "matmul FLOPs counted by torch.utils.flop_counter; not a wall-clock or CPU-speed claim",
            "pass": {"flops_linear_in_topk": bool(linear), "flops_independent_of_expert_count": bool(independent_of_experts)}}


def check_collapse() -> dict:
    """The load-balance loss separates a collapsed router from a balanced one, and a few steps on it pull the collapsed router back."""
    model, state, _ = attached("delta", seed=3)
    layer = micromoe.moe_modules(model)[0]
    x = torch.randn(1, 64, 64, generator=torch.Generator().manual_seed(1)) + 2.0

    def aux() -> torch.Tensor:
        state.reset()
        layer(x)
        return micromoe.aux_loss(state)

    balanced = float(aux())
    with torch.no_grad():
        layer.router.weight[0] = 0.01
    collapsed = float(aux())
    # one normalised step against the gradient (the top-k selection is a hard choice, so only a small step is meaningful; long runs on the
    # balance loss alone have no reason to settle and are not tested)
    layer.router.weight.grad = None
    aux().backward()
    direction = layer.router.weight.grad.clone()
    step, after = 0.02, collapsed
    start = layer.router.weight.detach().clone()
    for _ in range(6):
        with torch.no_grad():
            layer.router.weight.copy_(start - step * direction / (direction.norm() + 1e-12))
        after = float(aux())
        if after < collapsed:
            break
        step /= 2
    return {"kind": "router:collapse", "aux_balanced": round(balanced, 4), "aux_collapsed": round(collapsed, 4), "aux_after_step": round(after, 4),
            "step": step, "heavy_expert_gradient": round(float(direction[0].sum()), 4),
            "pass": {"collapse_costs_more": collapsed > balanced + 0.15, "step_against_gradient_lowers_it": after < collapsed,
                     "gradient_pushes_the_heavy_expert_down": float(direction[0].sum()) > 0}}


def check_seeds(kind: str) -> dict:
    a, _sa, _ = attached(kind, seed=4)
    b, _sb, _ = attached(kind, seed=4)
    same_init = all(torch.equal(x, y) for (_n, x), (_m, y) in zip(sorted(micromoe.trainable(a).items()), sorted(micromoe.trainable(b).items())))
    train, held = toy_rows(96, 6), toy_rows(32, 7)
    cpu = torch.device("cpu")

    def run(seed: int) -> float:
        model, state, _ = attached(kind, seed=4)
        upcycle_moe.run_training(model, state, train, held, collator=collate, device=cpu, epochs=2, batch=16, accum=1, lr=1e-3, router_lr=3e-3,
                                 aux=0.01, seed=seed, log=lambda *a, **k: None)
        return upcycle_moe.eval_loss(model, state, torch.utils.data.DataLoader(held, batch_size=32, collate_fn=collate), cpu)

    first, again, other = run(0), run(0), run(1)
    return {"kind": f"{kind}:seeds", "loss_run1": round(first, 6), "loss_run2": round(again, 6), "loss_other_seed": round(other, 6),
            "pass": {"same_seed_same_init": bool(same_init), "same_seed_same_result": abs(first - again) < 1e-6}}


def check_stability(kind: str) -> dict:
    model, state, _ = attached(kind, seed=5)
    ids = torch.randint(0, VOCAB, (2, SEQ), generator=torch.Generator().manual_seed(2))
    out: dict = {"kind": f"{kind}:stability"}
    with torch.no_grad():
        emb = model.get_input_embeddings()(ids)
        big = model(inputs_embeds=emb * 50.0).logits
    out["finite_large_activations"] = bool(torch.isfinite(big).all())
    model.train()
    state.reset()
    loss = model(**collate(toy_rows(8, 3))).loss + 0.01 * micromoe.aux_loss(state)
    loss.backward()
    out["finite_gradients"] = bool(all(torch.isfinite(p.grad).all() for p in micromoe.trainable(model).values() if p.grad is not None))
    try:
        half, _s2, _ = attached(kind, seed=5)
        half.to(torch.bfloat16)
        for prm in micromoe.trainable(half).values():  # the training setup: base in bf16, the trained MoE parameters in float32 (the module computes them in float32)
            prm.data = prm.data.float()
        with torch.no_grad():
            out["bf16_forward_finite"] = bool(torch.isfinite(half(input_ids=ids).logits.float()).all())
    except Exception as exc:  # explored, not required: reported with its reason
        out["bf16_forward_finite"] = f"failed: {type(exc).__name__}: {str(exc)[:120]}"
    out["pass"] = {"finite_large_activations": out["finite_large_activations"], "finite_gradients": out["finite_gradients"]}
    return out


def check_lean_loss(kind: str) -> dict:
    model, state, _ = attached(kind, seed=2)
    model.eval()
    g = torch.Generator().manual_seed(8)
    with torch.no_grad():  # equal experts or zero deltas make the router gradient exactly zero in theory; break the symmetry so every tensor has a real gradient
        for layer in micromoe.moe_modules(model):
            if kind == "full":
                for prm in layer.moe_experts.parameters():
                    prm.add_(torch.randn(prm.shape, generator=g) * 0.02)
            else:
                layer.b.copy_(torch.randn(layer.b.shape, generator=g) * 0.02)
    batch = collate(toy_rows(8, 4))

    def run(fn) -> tuple[float, dict]:
        model.zero_grad(set_to_none=True)
        state.reset()
        state.mask = batch["attention_mask"]
        loss = fn(model, batch)
        loss.backward()
        return float(loss), {n: p.grad.clone() for n, p in model.named_parameters() if p.grad is not None}

    ref_loss, ref_grads = run(lean_loss.reference_loss)
    out: dict = {"kind": f"{kind}:leanloss", "reference_loss": round(ref_loss, 6)}
    worst_value, worst_grad, same_keys = 0.0, 0.0, True
    for chunk, recompute in ((3, True), (1000, False)):
        value, grads = run(lambda m, b, c=chunk, r=recompute: lean_loss.selective_loss(m, b, chunk=c, recompute=r))
        worst_value = max(worst_value, abs(value - ref_loss))
        same_keys = same_keys and grads.keys() == ref_grads.keys()
        scale = max(float(gr.abs().max()) for gr in ref_grads.values()) + 1e-12  # one scale for all tensors: a tensor whose true gradient is ~0 has no meaningful own scale
        for n, gr in ref_grads.items():
            if n in grads:
                worst_grad = max(worst_grad, float((grads[n] - gr).abs().max()) / scale)
    out.update(worst_value_diff=worst_value, worst_gradient_diff_vs_largest_gradient=worst_grad, same_gradient_tensors=bool(same_keys),
               logit_rows_reference=int(batch["input_ids"].numel()), logit_rows_selective=int((batch["labels"][:, 1:] != -100).sum()))
    out["pass"] = {"same_value": worst_value < 1e-5, "same_gradients": worst_grad < 1e-4 and same_keys}
    return out


def check_profile(kind: str) -> dict:
    """Which operators really run: matmul calls of one MoE layer counted by the profiler (not by a formula), experts that get no token are never called,
    and how much of the layer's CPU time goes to routing and dispatch instead of expert matmuls. Informational on a tiny model; the pass conditions are the counts."""
    from torch.profiler import ProfilerActivity, profile

    model, _state, _cfg = attached(kind, experts=4, topk=2)
    layer = micromoe.moe_modules(model)[0]
    hidden = model.config.hidden_size
    g = torch.Generator().manual_seed(4)
    x = torch.randn(1, 16, hidden, generator=g)
    n = x.shape[0] * x.shape[1]
    real_route = layer.route

    def fixed(pairs: list[tuple[int, int]]):
        topi = torch.tensor(pairs, dtype=torch.long)
        probs = torch.full((n, 4), 0.25)
        return lambda flat: (probs, topi, torch.full((n, 2), 0.5))

    calls = {e: 0 for e in range(4)}
    hooks = []
    experts = list(layer.moe_experts) if kind == "full" else []
    for e, mod in enumerate(experts):
        hooks.append(mod.register_forward_hook(lambda _m, _i, _o, e=e: calls.__setitem__(e, calls[e] + 1)))

    def run_case(pairs):
        for e in calls:
            calls[e] = 0
        layer.route = fixed(pairs)
        with torch.no_grad(), profile(activities=[ProfilerActivity.CPU]) as prof:
            layer(x)
        return sum(ev.count for ev in prof.key_averages() if ev.key in ("aten::mm", "aten::addmm", "aten::bmm")), dict(calls)

    only_two, calls_two = run_case([(0, 1)] * n)
    all_four, calls_four = run_case([(t % 4, (t + 1) % 4) for t in range(n)])
    layer.route = real_route
    for h in hooks:
        h.remove()
    per_expert, shared = (3, 0) if kind == "full" else (2, 3)
    want_two, want_four = shared + per_expert * 2, shared + per_expert * 4

    layer.route = real_route
    with torch.no_grad(), profile(activities=[ProfilerActivity.CPU]) as prof:
        for _ in range(20):
            layer(x)
    rows = {ev.key: ev.self_cpu_time_total for ev in prof.key_averages()}
    matmul = sum(rows.get(k, 0) for k in ("aten::mm", "aten::addmm", "aten::bmm"))
    dispatch = sum(rows.get(k, 0) for k in ("aten::topk", "aten::softmax", "aten::nonzero", "aten::index_add_", "aten::index_add", "aten::index", "aten::index_select",
                                              "aten::scatter_", "aten::sum", "aten::div"))
    out = {"kind": f"{kind}:profile", "matmul_calls_two_experts_used": only_two, "expected_two": want_two, "matmul_calls_four_experts_used": all_four, "expected_four": want_four,
           "expert_module_calls_two": calls_two if kind == "full" else None, "expert_module_calls_four": calls_four if kind == "full" else None,
           "cpu_us_matmul": matmul, "cpu_us_routing_and_dispatch": dispatch,
           "dispatch_share_of_layer_cpu": round(dispatch / max(1, dispatch + matmul), 3),
           "note": "profiler counts of one layer on a 16-token input; the share is for a tiny layer on CPU and says nothing about a real model; memory traffic is not measured"}
    out["pass"] = {"matmuls_follow_the_experts_used": only_two == want_two and all_four == want_four}
    if kind == "full":
        out["pass"]["unused_experts_are_never_called"] = calls_two == {0: 1, 1: 1, 2: 0, 3: 0} and all(v == 1 for v in calls_four.values())
    return out


def check_ablation(kind: str) -> dict:
    """The routing ablations of research/moe/ablate.py do what they say, on a tiny decoder with a router and experts that really choose:
    top-1 gives each token one expert, a disabled expert gets no token and the others share the top-k, random routing changes the output, an impossible setting is
    refused, and the original routing is back (bit-identical output) after the block."""
    import ablate

    model, state, _cfg = attached(kind, experts=4, topk=2)
    g = torch.Generator().manual_seed(3)
    with torch.no_grad():
        for layer in micromoe.moe_modules(model):
            layer.router.weight.copy_(torch.randn(layer.router.weight.shape, generator=g) * 0.5)
            if kind == "full":
                for prm in layer.moe_experts.parameters():
                    prm.add_(torch.randn(prm.shape, generator=g) * 0.05)
            else:
                layer.b.copy_(torch.randn(layer.b.shape, generator=g) * 0.05)
    ids = torch.randint(4, VOCAB, (1, 24), generator=g)
    n = ids.shape[1]

    def forward():
        with torch.no_grad():
            return model(input_ids=ids).logits.float()

    def under(**kw):
        state.clear_stats()
        state.collect = True
        with ablate.routing(model, **kw):
            out = forward()
        state.collect = False
        return out, {layer: [float(x) for x in c] for layer, c in state.counts.items()}

    ref = forward()
    top1, c1 = under(topk=1)
    dis, cd = under(disabled=(2,), topk=2)
    rnd, _ = under(random_seed=7)
    refused = False
    try:
        with ablate.routing(model, topk=4, disabled=(0,)):
            pass
    except ValueError:
        refused = True
    again = forward()
    return {"kind": f"{kind}:ablate", "layers_counted": len(c1),
            "pass": {"top1_gives_each_token_one_expert": bool(c1) and all(abs(sum(c) - n) < 1e-6 for c in c1.values()),
                     "a_disabled_expert_gets_no_token": bool(cd) and all(c[2] == 0 for c in cd.values()) and all(abs(sum(c) - 2 * n) < 1e-6 for c in cd.values()),
                     "random_routing_changes_the_output": float((rnd - ref).abs().max()) > 1e-4,
                     "top1_changes_the_output": float((top1 - ref).abs().max()) > 1e-7,
                     "an_impossible_setting_is_refused": refused,
                     "the_original_routing_is_back_bit_identical": bool(torch.equal(again, ref))}}


def check_native() -> dict:
    """The numpy specification of the native delta layer (vsae/runtime/delta_moe.py) against the PyTorch module, same weights, same inputs: the output agrees for top-1, top-2
    and all experts, and the int8 version of the shared matrices and the factors stays close. This is what the native runtime is later compared with."""
    import numpy as np

    from vsae.runtime import delta_moe as dm

    model, _state, _cfg = attached("delta", experts=4, topk=2)
    g = torch.Generator().manual_seed(8)
    layer = micromoe.moe_modules(model)[0]
    with torch.no_grad():
        layer.router.weight.copy_(torch.randn(layer.router.weight.shape, generator=g) * 0.5)
        layer.b.copy_(torch.randn(layer.b.shape, generator=g) * 0.05)
    x = torch.randn(1, 16, model.config.hidden_size, generator=g)
    native = dm.from_torch(layer)
    flat = x.reshape(-1, x.shape[-1]).numpy()
    worst, per_k = 0.0, {}
    for k in (1, 2, 4):
        layer.topk = k
        with torch.no_grad():
            want = layer(x).reshape(-1, x.shape[-1]).float().numpy()
        got = dm.forward(native, flat, k)
        per_k[k] = float(np.abs(got - want).max() / (np.abs(want).max() + 1e-9))
        worst = max(worst, per_k[k])
    layer.topk = 2
    with torch.no_grad():
        want2 = layer(x).reshape(-1, x.shape[-1]).float().numpy()
    q_err = float(np.abs(dm.forward(dm.quantized(native), flat, 2) - want2).max() / (np.abs(want2).max() + 1e-9))
    return {"kind": "delta:native", "relative_difference_by_topk": per_k, "int8_relative_difference_top2": round(q_err, 5), "sizes": dm.sizes(native),
            "pass": {"float32_equals_pytorch": worst < 1e-4, "int8_stays_close": q_err < 0.08}}


def check_device_follows_dense(kind: str) -> dict:
    """The router and the expert parts are created on the CPU and must end where the dense layer is. Checked on the meta device, which needs no GPU: a model
    "on the GPU" is a model on a device other than the CPU. (Before 05.12.2026 they stayed on the CPU and a GPU run would have failed at the first forward.)"""
    with torch.device("meta"):
        model = tiny(1)
    micromoe.attach(model, layers="all", experts=4, topk=2, kind=kind, rank=8, seed=1)
    devices = {p.device.type for n, p in model.named_parameters() if "router" in n or ".a" == n[-2:] or ".b" == n[-2:] or "moe_experts" in n}
    every = {p.device.type for p in model.parameters()}
    return {"kind": f"{kind}:device", "devices_of_the_new_parts": sorted(devices), "devices_of_the_model": sorted(every),
            "pass": {"new_parts_follow_the_dense_layer": devices == {"meta"}, "whole_model_on_one_device": every == {"meta"}}}


def structure_plan() -> list:
    plan = []
    for kind in micromoe.KINDS:
        plan += [(f"{kind}:reference", lambda k=kind: check_reference(k)), (f"{kind}:sparse", lambda k=kind: check_sparse(k)),
                 (f"{kind}:seeds", lambda k=kind: check_seeds(k)), (f"{kind}:stability", lambda k=kind: check_stability(k)),
                 (f"{kind}:leanloss", lambda k=kind: check_lean_loss(k))]
    return plan + [("router:collapse", check_collapse)]


STAGES = {
    "structure": structure_plan,
    "learning": lambda: [(f"{k}:learning", lambda k=k: check_kind(k)) for k in micromoe.KINDS],
    "distill": lambda: [("distillation", check_distillation)],
    "profile": lambda: [(f"{k}:profile", lambda k=k: check_profile(k)) for k in micromoe.KINDS],
    "ablate": lambda: [(f"{k}:ablate", lambda k=k: check_ablation(k)) for k in micromoe.KINDS],
    "native": lambda: [("delta:native", check_native)],
    "device": lambda: [(f"{k}:device", lambda k=k: check_device_follows_dense(k)) for k in micromoe.KINDS],
}
#: "all" runs the stages T-304 has always meant; profile is separate (T-329) so a flaw in the newest check cannot hold the training tasks back.
DEFAULT_STAGES = ("structure", "learning", "distill")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", default="EXP-007")
    p.add_argument("--label", default="micromoe-selftest")
    p.add_argument("--run", default="0")
    p.add_argument("--stages", choices=("all", *STAGES), default="all",
                   help="structure = fast checks of the layer and the loss, learning = training loop checks, distill = distillation check")
    a = p.parse_args(argv)
    names = list(DEFAULT_STAGES) if a.stages == "all" else [a.stages]
    plan = [item for n in names for item in STAGES[n]()]
    a.out.mkdir(parents=True, exist_ok=True)
    target = a.out / f"{a.exp}_{a.label}_{a.run}.json"
    results: list[dict] = []
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def write(complete: bool) -> None:
        ok_now = all(all(r["pass"].values()) for r in results)
        doc = {"experiment": a.exp, "label": a.label, "kind": "self-test of the MicroMoE code on a tiny random decoder (CPU); no language measurement",
               "started_at": started, "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": a.run,
               "decision": None, "speed": None, "torch": torch.__version__, "stages": a.stages, "complete": complete,
               "planned_checks": [n for n, _ in plan], "all_passed": bool(complete and ok_now), "machine_memory_mb": machine_memory_mb(),
               "torch_threads": torch.get_num_threads(), "checks": results}
        target.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")

    print(f"memory of the machine (MB): {machine_memory_mb()}; torch threads {torch.get_num_threads()}", flush=True)
    for name, fn in plan:
        t0 = time.monotonic()
        print(f"[{name}] start {memory_mb()}", flush=True)
        try:
            res = fn()
        except Exception as exc:  # a failing check must leave its reason and must not stop the others
            res = {"kind": name, "error": f"{type(exc).__name__}: {str(exc)[:300]}", "pass": {"ran_without_error": False}}
        res["check"], res["seconds"], res["memory_mb"] = name, round(time.monotonic() - t0, 1), memory_mb()
        results.append(res)
        write(False)
        print(f"[{name}] done in {res['seconds']} s {res['memory_mb']} pass={res['pass']}", flush=True)
    write(True)
    ok = all(all(r["pass"].values()) for r in results)
    for r in results:
        print(r["check"], {x: v for x, v in r.items() if isinstance(v, (int, float, bool)) and x not in ("pass", "seconds")}, flush=True)
    print("ALL PASSED" if ok else "SOME CHECKS FAILED", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
