"""Progressive expert quantisation with router fine-tuning, in the structure of GEMQ (Deng et al., ICML 2026, PMLR v306) - a SIMPLIFIED implementation, not a reproduction.

The stages follow the paper's outline: (1) at every stage the importance of every expert is measured again, from the routing share of the model as it is NOW and the
quantisation error of each option; (2) one global allocation of bits over all experts (research/moe/lowbit.py `allocate`); (3) the experts are rounded from their ORIGINAL
weights; (4) the routers are fine-tuned on the quantised experts, because rounding moves the routing decisions; (5) the next, smaller budget. What differs from the paper:
the importance is the routing share times the relative rounding error (no layer-output error analysis), the allocation is a greedy walk along the convex hull of every item
(not a solver), the quantiser is plain group-wise rounding (no calibration data, no GPTQ), and the router fine-tuning is the same cross-entropy plus balance loss as the
original training. Whether it matches the paper's numbers is not claimed; the reference implementation (github.com/jndeng/GEMQ) was not run here.

Only the routers train in stage (4): every other tensor is frozen for the duration and its flag is put back afterwards. The quantised experts are fake-quantised floats: this
measures quality at a bit budget, not memory or speed.
"""

from __future__ import annotations

from contextlib import contextmanager


@contextmanager
def only_routers_train(model):
    """requires_grad is True for the routers and False for everything else; the old flags come back on exit."""
    old = {n: p.requires_grad for n, p in model.named_parameters()}
    try:
        for n, p in model.named_parameters():
            p.requires_grad_(".router." in n)
        yield
    finally:
        for n, p in model.named_parameters():
            p.requires_grad_(old[n])


def finetune_router(model, state, train: list[dict], held: list[dict], *, collator, device, epochs: float, batch: int, accum: int, lr: float, aux: float, seed: int,
                    loss_mode: str = "full", stop_at: float | None = None, scaler_on: bool = False) -> dict:
    import upcycle_moe

    with only_routers_train(model):
        return upcycle_moe.run_training(model, state, train, held, collator=collator, device=device, epochs=epochs, batch=batch, accum=accum, lr=lr, router_lr=lr, aux=aux,
                                        seed=seed, stop_at=stop_at, loss_mode=loss_mode, scaler_on=scaler_on, log=lambda *a, **k: None, progress_every=0)


def routing_share(model, state, run_pass) -> dict[int, list[float]]:
    """The share of the tokens every expert of every MoE layer gets, from one pass of `run_pass()` over the measurement questions."""
    import micromoe

    state.clear_stats()
    state.collect = True
    try:
        run_pass()
    finally:
        state.collect = False
    return {int(layer): rep["share"] for layer, rep in micromoe.routing_report(state).items()}


def progressive(model, state, *, options: list[str], budgets: list[float], measure, tune, run_pass, group: int = 64, items=None) -> dict:
    """The stages. measure() -> {"accuracy": ...} on the evaluation questions, tune() fine-tunes the routers and returns its history, run_pass() runs the measurement questions once
    (for the routing share). Returns one row per stage with the accuracy before and after the router fine-tuning, and puts the original expert and router weights back at the end."""
    import torch

    import lowbit
    import lowbit_ladder as ladder

    items = items if items is not None else ladder.items_of(model, "experts")
    originals = [(it, ladder.view(it).clone()) for it in items]
    routers = {n: p.detach().clone() for n, p in model.named_parameters() if ".router." in n}
    rows = [{"stage": "16bit", "budget_bits": 16.0, **measure()}]
    try:
        for budget in budgets:
            with torch.no_grad():
                for it, orig in originals:  # quantise from the original weights, never a rounded copy of a rounded copy
                    ladder.view(it).copy_(orig)
            share = routing_share(model, state, run_pass)  # the importance is measured again, on the model of this stage
            err = {it["name"]: {o: lowbit.relative_error(orig, o, group=group) for o in options} for it, orig in originals}

            def importance(it):
                parts = it["name"].replace("[", ".").replace("]", "").split(".")
                layer = int(parts[parts.index("layers") + 1])
                e = it["index"] if it["index"] is not None else int(parts[parts.index("moe_experts") + 1])
                s = share.get(layer, [])
                return max((s[e] if e < len(s) else 0.0) * len(s), 1e-3)

            alloc = lowbit.allocate([{"name": it["name"], "weights": it["weights"], "error": err[it["name"]], "importance": importance(it)} for it, _ in originals], options, budget, group=group)
            with torch.no_grad():
                for it, orig in originals:
                    ladder.view(it).copy_(lowbit.fake_quant(orig, alloc["pick"][it["name"]], group=group).to(orig.dtype))
            before = measure()
            history = tune()
            after = measure()
            rows.append({"stage": f"gemq@{budget}", "budget_bits": budget, "average_bits_of_experts": alloc["average_bits"],
                         "schemes": {o: sum(1 for v in alloc["pick"].values() if v == o) for o in options}, "accuracy_before_router_tuning": before.get("accuracy"),
                         "accuracy_after_router_tuning": after.get("accuracy"), "after": after, "router_tuning": {"history": history.get("history"), "steps": history.get("steps")}})
    finally:
        with torch.no_grad():
            for it, orig in originals:
                ladder.view(it).copy_(orig)
            for n, p in model.named_parameters():
                if n in routers:
                    p.copy_(routers[n])
    return {"rows": rows, "note": "simplified GEMQ-style progressive allocation with router fine-tuning; fake quantisation; not a reproduction of the paper"}
