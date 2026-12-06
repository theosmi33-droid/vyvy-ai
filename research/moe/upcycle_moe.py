#!/usr/bin/env python3
"""Train a Vyvy-DE-MicroMoE: upcycle a small dense decoder into experts behind a learned router (EXP-007).

Same data, same prompt, same decision as training/train_lora.py, so the result sits in one table with the LoRA
runs: the sentences of data/train, the holdout lock, the benchmark's prompt, loss only on the answer, the
development set measured with the route decision (log-probability of each intent). Only router and experts train;
attention, embeddings and norms are the shared, frozen weights of the pinned base revision.

    python research/moe/upcycle_moe.py --base Qwen/Qwen2.5-0.5B-Instruct --name micromoe-v0 --kind delta --experts 4 --topk 2

Writes <out>/micromoe/micromoe.safetensors (+ micromoe_config.json) and <out>/manifest.json. There is no GGUF:
llama.cpp has no such architecture. The manifest says so; a CPU speed number for this model does not exist yet.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # the repository root: research/moe/upcycle_moe.py
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "training"))  # train_lora: data loading, prompt and route decision shared with the loop
sys.path.insert(0, str(Path(__file__).resolve().parent))

import lean_loss  # noqa: E402
import micromoe  # noqa: E402


def pinned_revision(base: str) -> str:
    """The fixed Hugging Face commit: models.json (product bases) or the research pins; never 'latest'."""
    for path, key in ((ROOT / "models.json", "base"), (ROOT / "research" / "catalog" / "base_revisions.json", "base")):
        if path.exists():
            found = json.loads(path.read_text(encoding="utf-8")).get(key, {}).get(base)
            if found:
                return found
    raise SystemExit(f"{base} has no pinned revision (models.json or research/catalog/base_revisions.json)")


def to_device(batch: dict, device) -> dict:
    return {k: v.to(device) for k, v in batch.items()}


def write_spec(directory: Path, model, base: str, revision: str, name: str) -> dict:
    """Vyvy Model Specification next to the weights (vsae/model/spec.py), checked right away. The licence of the base comes from the
    catalogue; a base without a recorded licence gets no specification and the manifest says so."""
    from vsae.model import spec as model_spec

    licence = json.loads((ROOT / "research" / "catalog" / "base_revisions.json").read_text(encoding="utf-8")).get("license", {}).get(base)
    if not licence:
        return {"written": False, "reason": f"no licence recorded for {base} in research/catalog/base_revisions.json"}
    document = model_spec.build(directory, base_config=model.config.to_dict(), base_repo=base, base_revision=revision, base_license=licence,
                                license_id=licence, version="0.0.0-research", name=name)
    (directory / model_spec.SPEC_FILE).write_text(json.dumps(document, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return {"written": True, "verified": model_spec.verify(directory), "spec_sha256": document["spec_sha256"]}


def eval_loss(model, state, loader, device, loss_fn=None) -> float:
    import torch

    loss_fn = loss_fn or lean_loss.reference_loss

    model.eval()
    total, n = 0.0, 0
    with torch.no_grad():
        for batch in loader:
            batch = to_device(batch, device)
            state.mask = batch["attention_mask"]
            value = loss_fn(model, batch)
            k = int((batch["labels"][:, 1:] != -100).sum())
            total += float(value) * k
            n += k
    state.mask = None
    return total / max(n, 1)


def run_training(model, state, train_data: list[dict], eval_data: list[dict], *, collator, device, epochs: float, batch: int,
                 accum: int, lr: float, router_lr: float, aux: float, seed: int, stop_at: float | None = None,
                 scaler_on: bool = False, log=print, kd=None, kd_weight: float = 0.0, loss_mode: str = "full", checkpointer=None, progress_every: int = 50) -> dict:
    """The training loop: AdamW on router and experts, cosine schedule, auxiliary load-balance loss, early stopping on the
    validation loss with the best weights kept. Returns the history; the model ends with its best weights.
    With a checkpointer (research/moe/checkpointing.py) the run saves its complete state every few minutes and resumes from the newest verified checkpoint of the same run."""
    import torch
    from torch.utils.data import DataLoader

    torch.manual_seed(seed)
    loss_fn = lean_loss.LOSSES[loss_mode]
    params = micromoe.trainable(model)
    router = [p for n, p in params.items() if ".router." in n]
    experts = [p for n, p in params.items() if ".router." not in n]
    opt = torch.optim.AdamW([{"params": experts, "lr": lr}, {"params": router, "lr": router_lr}], weight_decay=0.0)
    loader = DataLoader(train_data, batch_size=batch, shuffle=True, collate_fn=collator, generator=torch.Generator().manual_seed(seed))
    eval_loader = DataLoader(eval_data, batch_size=batch, shuffle=False, collate_fn=collator) if eval_data else None
    steps = max(1, math.ceil(len(loader) / accum) * math.ceil(epochs))
    warm = max(1, round(0.03 * steps))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / warm) * 0.5 * (1 + math.cos(math.pi * min(1.0, s / steps))))
    scaler = torch.amp.GradScaler("cuda", enabled=scaler_on)
    history, best, best_loss, bad, stopped = [], None, float("inf"), 0, False
    step = 0
    t_start = time.monotonic()
    win_t, win_real, win_padded = t_start, 0, 0
    start_epoch, skip, carry, elapsed0, resumed = 0, 0, (0.0, 0.0, 0.0, 0), 0.0, None
    if checkpointer is not None and checkpointer.resume_allowed:
        found = checkpointer.latest()
        if found is not None:
            tensors, best_t, st = checkpointer.load(found)
            with torch.no_grad():
                for n, p in params.items():
                    p.copy_(tensors[n].to(device=p.device, dtype=p.dtype))
            opt.load_state_dict(st["opt"])
            sched.load_state_dict(st["sched"])
            scaler.load_state_dict(st["scaler"])
            history, best_loss, bad, step = st["history"], st["best_loss"], st["bad"], st["step"]
            best = best_t
            start_epoch, skip, carry, elapsed0 = st["epoch"], st["i_done"], tuple(st["carry"]), st["elapsed_s"]
            torch.set_rng_state(st["rng_cpu"])
            if torch.cuda.is_available() and st.get("rng_cuda"):
                torch.cuda.set_rng_state_all(st["rng_cuda"])
            loader.generator.set_state(st["gen_epoch_start"])
            if stop_at is not None:
                stop_at -= elapsed0  # the time budget counts the time the earlier sessions already used
            resumed = {"from": found.name, "step": step, "epoch": start_epoch, "batches_done_in_epoch": skip, "elapsed_s": round(elapsed0, 1)}
            log(json.dumps({"resumed": resumed}), flush=True)

    def snapshot(epoch_next: int, i_done: int, gen_state, sums: tuple) -> None:
        st = {"opt": opt.state_dict(), "sched": sched.state_dict(), "scaler": scaler.state_dict(), "history": history, "best_loss": best_loss, "bad": bad, "step": step,
              "epoch": epoch_next, "i_done": i_done, "carry": list(sums), "elapsed_s": elapsed0 + time.monotonic() - t_start,
              "rng_cpu": torch.get_rng_state(), "rng_cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else [], "gen_epoch_start": gen_state}
        folder = checkpointer.save(tensors=params, best=best, state=st, step=step)
        log(json.dumps({"checkpoint": folder.name, "seconds": round(checkpointer.last_save_s, 2)}), flush=True)

    for epoch in range(start_epoch, math.ceil(epochs)):
        model.train()
        gen0 = loader.generator.get_state()
        if resumed and epoch == start_epoch:
            run_loss, run_aux, run_kd, seen = carry
            seen = int(seen)
            skip_i = skip
        else:
            run_loss = run_aux = run_kd = 0.0
            seen = 0
            skip_i = 0
        for i, b in enumerate(loader):
            if i < skip_i:
                continue  # the batches this epoch had already consumed before the session ended (same shuffle: the generator state was restored)
            real_tokens, padded_tokens = int(b["attention_mask"].sum()), int(b["input_ids"].numel())
            win_real, win_padded = win_real + real_tokens, win_padded + padded_tokens
            b = to_device(b, device)
            state.reset()
            state.mask = b["attention_mask"]
            loss = loss_fn(model, b)
            balance = micromoe.aux_loss(state).to(loss.device)
            extra = torch.zeros((), device=loss.device)
            if kd is not None and kd_weight > 0:
                extra = kd.loss(model, device)
                run_kd += float(extra)
            scaler.scale((loss + aux * balance + kd_weight * extra) / accum).backward()
            run_loss += float(loss)
            run_aux += float(balance)
            seen += 1
            if (i + 1) % accum == 0 or i + 1 == len(loader):
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(list(params.values()), 1.0)
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
                sched.step()
                step += 1
                if progress_every and step % progress_every == 0:
                    now = time.monotonic()
                    span = max(now - win_t, 1e-9)
                    log(json.dumps({"progress": {"step": step, "of": steps, "epoch": epoch + 1, "train_loss": round(run_loss / max(seen, 1), 5), "real_tokens_per_s": round(win_real / span, 1),
                                                 "padding_share": round(1 - win_real / max(win_padded, 1), 4), "minutes": round((elapsed0 + now - t_start) / 60, 1)}}), flush=True)
                    win_t, win_real, win_padded = now, 0, 0
                if checkpointer is not None and checkpointer.due():
                    snapshot(epoch, i + 1, gen0, (run_loss, run_aux, run_kd, seen))
            if stop_at is not None and time.monotonic() >= stop_at:
                stopped = True
                break
        state.mask = None
        entry = {"epoch": epoch + 1, "train_loss": round(run_loss / max(seen, 1), 5), "aux": round(run_aux / max(seen, 1), 4), "steps": step}
        if kd is not None:
            entry["kd"] = round(run_kd / max(seen, 1), 4)
        if eval_loader is not None:
            entry["eval_loss"] = round(eval_loss(model, state, eval_loader, device, loss_fn), 5)
        history.append(entry)
        log(json.dumps(entry), flush=True)
        current = entry.get("eval_loss", entry["train_loss"])
        if current < best_loss - 1e-4:
            best_loss, bad = current, 0
            best = {n: p.detach().clone().cpu() for n, p in params.items()}
        else:
            bad += 1
        if stopped or bad >= 1 and eval_loader is not None:
            break
        if checkpointer is not None and epoch + 1 < math.ceil(epochs):
            snapshot(epoch + 1, 0, loader.generator.get_state(), (0.0, 0.0, 0.0, 0))
    if best is not None:
        with torch.no_grad():
            for n, p in params.items():
                p.copy_(best[n].to(p.device))
    return {"history": history, "best_loss": best_loss, "stopped_at_time": stopped, "steps": step, "resumed": resumed,
            "checkpoints": checkpointer.saves if checkpointer is not None else 0}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Train a Vyvy-DE-MicroMoE by sparse upcycling")
    p.add_argument("--base", default="Qwen/Qwen2.5-0.5B-Instruct")
    p.add_argument("--name", default="micromoe")
    p.add_argument("--train", type=Path, nargs="*", help="training files (default: data/train/*.jsonl)")
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument("--kind", choices=micromoe.KINDS, default="delta", help="full = expert copies of the MLP, delta = low-rank expert deltas on one shared MLP")
    p.add_argument("--experts", type=int, default=4)
    p.add_argument("--topk", type=int, default=2)
    p.add_argument("--rank", type=int, default=16, help="rank of the expert deltas (kind delta)")
    p.add_argument("--layers", default="even", help="all, even, odd, last:N, first:N or a list such as 2,4,6")
    p.add_argument("--noise", type=float, default=0.0, help="relative noise added to copied experts (kind full)")
    p.add_argument("--jitter", type=float, default=0.01, help="router noise while training")
    p.add_argument("--epochs", type=float, default=3)
    p.add_argument("--eval-share", type=float, default=0.1)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--router-lr", type=float, default=1e-3)
    p.add_argument("--aux", type=float, default=0.01, help="weight of the load-balance loss")
    p.add_argument("--loss", choices=sorted(lean_loss.LOSSES), default="full", help="full = logits of every position (reference); selective = logits only where a label exists, in chunks (same value, less memory)")
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--grad-accum", type=int, default=2)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--stop-after", type=float, default=0, help="minutes after the start at which training stops (0 = no limit)")
    p.add_argument("--soft-labels", type=Path, help="teacher scores from research/moe/distill_teacher.py: adds decision-level distillation")
    p.add_argument("--kd-weight", type=float, default=1.0)
    p.add_argument("--kd-temp", type=float, default=2.0)
    p.add_argument("--kd-per-step", type=int, default=2, help="sentences with teacher scores added to every micro-batch")
    p.add_argument("--load-4bit", action="store_true", help="frozen base weights in 4 bit (bitsandbytes NF4): the 7B class on one T4; router and experts stay full precision")
    p.add_argument("--smoke", action="store_true", help="a few real optimiser steps first (research/moe/cuda_smoke.py): devices, dtypes, gradients, frozen base, checkpoint, VRAM peak; exit 3 on failure")
    p.add_argument("--grad-checkpointing", action="store_true", help="recompute activations in the backward pass: less VRAM, more time")
    p.add_argument("--profile-steps", type=int, default=0, help="before the training: time the phases of this many real micro-batches and profile the operators (research/moe/profile_steps.py); nothing is trained")
    p.add_argument("--progress-every", type=int, default=50, help="a progress line with tokens per second every this many optimiser steps (0 = off)")
    p.add_argument("--checkpoint-dir", type=Path, help="save the complete training state here every few minutes and resume from the newest verified checkpoint of the same run (research/moe/checkpointing.py)")
    p.add_argument("--checkpoint-minutes", type=float, default=8.0, help="minutes between checkpoints (never more often than twenty times the time one save takes)")
    p.add_argument("--no-resume", action="store_true", help="write checkpoints but do not resume from an earlier one")
    p.add_argument("--keep-checkpoints", action="store_true", help="keep the checkpoint folder after a finished run (default: removed, the result is the weights and the manifest)")
    p.add_argument("--dev-eval", type=Path, help="development set; base model and trained model are measured on it, never used for choices")
    args = p.parse_args(argv)
    stop_at = time.monotonic() + args.stop_after * 60 if args.stop_after > 0 else None

    import torch
    import bench
    import check_holdout_leak
    import relabel_v2
    import train_lora as tl
    from transformers import AutoModelForCausalLM, AutoTokenizer

    paths = args.train or sorted((ROOT / "data" / "train").glob("*.jsonl"))
    if not paths:
        raise SystemExit("No training data (data/train/*.jsonl).")
    if check_holdout_leak.main(["--train", *map(str, paths)]) != 0:
        raise SystemExit("Holdout lock failed; not training.")
    intents = bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8"))
    rows = tl.load_rows(paths, intents)
    prompt_name = bench.prompt_for(args.base)
    system = bench.PROMPTS[prompt_name]
    dev_rows = []
    if args.dev_eval:
        dev_rows = [{"text": i["text"], "answer": json.dumps({"intent": i["expected_intent"]})}
                    for i in json.loads(args.dev_eval.read_text(encoding="utf-8"))["items"]]
    revision = pinned_revision(args.base)
    print(f"Base model: {args.base}@{revision[:7]} · prompt {prompt_name}", flush=True)
    tok = AutoTokenizer.from_pretrained(args.base, revision=revision)
    train_rows, eval_rows = tl.split_rows(rows, args.eval_share)
    data = [tl.encode(tok, r, system) for r in train_rows]
    eval_data = [tl.encode(tok, r, system) for r in eval_rows]
    print(f"Training sentences: {len(data)} · validation sentences: {len(eval_data)}", flush=True)
    collator = tl.collate(tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    dtype = torch.float16 if device.type == "cuda" else torch.float32
    if args.load_4bit:
        from transformers import BitsAndBytesConfig

        model = AutoModelForCausalLM.from_pretrained(
            args.base, revision=revision, dtype=torch.float16, device_map={"": 0},
            quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16, bnb_4bit_use_double_quant=True))
    else:
        model = AutoModelForCausalLM.from_pretrained(args.base, dtype=dtype, revision=revision).to(device)
    if args.grad_checkpointing:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
    base_params = sum(q.numel() for q in model.parameters())
    base_dev = tl.validation_accuracy(model, tok, dev_rows, system, intents) if dev_rows else None
    print(f"Dense base on the development set: {base_dev}", flush=True)

    kd = None
    if args.soft_labels:
        import distill

        teacher = json.loads(args.soft_labels.read_text(encoding="utf-8"))
        if teacher["intents"] != list(intents):
            raise SystemExit("the teacher scores were made for a different intent list")
        kd = distill.KD(tok, system, intents, train_rows, teacher, temp=args.kd_temp, per_step=args.kd_per_step, seed=args.seed)
        print(f"Distillation: {len(kd.items)} sentences with scores of {teacher['teacher']}", flush=True)
    t0 = time.monotonic()
    state, cfg = micromoe.attach(model, layers=args.layers, experts=args.experts, topk=args.topk, kind=args.kind, rank=args.rank,
                                 noise=args.noise, jitter=args.jitter, seed=args.seed)
    report = micromoe.param_report(model)
    print(f"Parameters: {json.dumps(report)} (dense base {base_params})", flush=True)
    smoke = None
    if args.smoke:
        import cuda_smoke

        smoke = cuda_smoke.run(model, state, data, collator=collator, device=device, batch=args.batch, loss_fn=lean_loss.LOSSES[args.loss], aux=args.aux, cfg=cfg,
                               base={"model": args.base, "revision": revision}, out=args.out)
        print(json.dumps({k: smoke.get(k) for k in ("passed", "checks", "peak_reserved_gb", "calibration", "error", "skipped")}), flush=True)
        if not smoke["passed"]:
            raise SystemExit(3)
    import profile_steps

    efficiency = {"tokens": profile_steps.token_stats(data)}
    print(json.dumps({"token_stats": efficiency["tokens"]}), flush=True)
    if args.profile_steps > 0 and not (smoke and not smoke.get("passed")):
        try:
            efficiency["profile"] = profile_steps.profile(model, state, data, collator=collator, device=device, batch=args.batch, loss_fn=lean_loss.LOSSES[args.loss], aux=args.aux, steps=args.profile_steps)
            print(json.dumps({"profile": {k: v for k, v in efficiency["profile"].items() if k != "top_operators"}}), flush=True)
            for o in efficiency["profile"]["top_operators"][:8]:
                print("  ", json.dumps(o), flush=True)
        except Exception as exc:  # noqa: BLE001  (a profile that fails must not stop the training)
            efficiency["profile"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
            print(json.dumps({"profile_error": efficiency["profile"]["error"]}), flush=True)
    checkpointer = None
    if args.checkpoint_dir is not None:
        import checkpointing

        train_hash = hashlib.sha256(json.dumps({x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in [*paths, *([relabel_v2.OUT] if relabel_v2.OUT.exists() else [])]}, sort_keys=True).encode()).hexdigest()
        identity = {"base": args.base, "base_revision": revision, "kind": args.kind, "experts": args.experts, "topk": args.topk, "rank": args.rank, "layers": args.layers,
                    "lr": args.lr, "router_lr": args.router_lr, "aux": args.aux, "batch": args.batch, "accum": args.grad_accum, "epochs": args.epochs, "seed": args.seed,
                    "loss": args.loss, "load_4bit": args.load_4bit, "train_data_sha256": train_hash, "kd": bool(kd)}
        checkpointer = checkpointing.Checkpointer(args.checkpoint_dir, identity, every_s=args.checkpoint_minutes * 60, resume=not args.no_resume,
                                                  info={"code_commit": os.environ.get("VYVY_COMMIT"), "device": str(device), "name": args.name})
    result = run_training(model, state, data, eval_data, collator=collator, device=device, epochs=args.epochs, batch=args.batch,
                          accum=args.grad_accum, lr=args.lr, router_lr=args.router_lr, aux=args.aux, seed=args.seed, stop_at=stop_at,
                          scaler_on=dtype == torch.float16, kd=kd, kd_weight=args.kd_weight if kd else 0.0, loss_mode=args.loss, checkpointer=checkpointer, progress_every=args.progress_every)
    model.eval()
    state.clear_stats()
    state.collect = True
    misses: list[dict] = []
    val_acc = tl.validation_accuracy(model, tok, eval_rows, system, intents, misses)
    dev_acc = tl.validation_accuracy(model, tok, dev_rows, system, intents) if dev_rows else None
    state.collect = False
    routing = micromoe.routing_report(state)
    saved = micromoe.save(model, cfg, args.out / "micromoe", {"model": args.base, "revision": revision})
    spec_info = write_spec(args.out / "micromoe", model, args.base, revision, args.name)
    minutes = round((time.monotonic() - t0) / 60, 1)
    manifest = {
        "name": args.name, "architecture": "vyvy-micromoe", "base": args.base, "base_revision": revision,
        "training_git_commit": os.environ.get("VYVY_COMMIT"),
        "train_files": {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in [*paths, *([relabel_v2.OUT] if relabel_v2.OUT.exists() else [])]},
        "train_sentences": len(rows), "validation_sentences": len(eval_rows), "prompt": prompt_name,
        "variant": f"micromoe-{args.kind}", "rank": args.rank if args.kind == "delta" else None, "lr": args.lr, "epochs": args.epochs,
        "val_accuracy": val_acc, "val_misses": misses, "validation": result["history"], "stopped_at_time": result["stopped_at_time"],
        "moe": {**cfg, "load_4bit": args.load_4bit, "grad_checkpointing": args.grad_checkpointing, "router_lr": args.router_lr, "aux_weight": args.aux, "jitter": args.jitter, "seed": args.seed, "loss": args.loss},
        "parameters": {**report, "dense_base": base_params},
        "accounting": __import__("vram_check").accounting(model.config.to_dict(), kind=args.kind, experts=args.experts, topk=args.topk, rank=args.rank, moe_layers=len(cfg["layers"])),
        "routing": routing, "saved": saved, "model_spec": spec_info, "minutes": minutes,
        "distillation": ({"teacher": teacher["teacher"], "teacher_revision": teacher["teacher_revision"], "sentences": len(kd.items), "weight": args.kd_weight,
                          "temperature": args.kd_temp, "teacher_label_agreement": teacher["agreement"]["agreement"]} if kd else None),
        "export": {"gguf": False, "reason": "llama.cpp has no routed expert deltas for this architecture; a CPU speed and size figure needs an own runtime backend (research/ROADMAP.md)"},
        "dev_eval": ({"n": len(dev_rows), "sha256": hashlib.sha256(args.dev_eval.read_bytes()).hexdigest(), "base_accuracy": base_dev,
                      "trained_accuracy": dev_acc, "note": "route decision as the benchmark; the dense base on the same questions; not used to choose anything"}
                     if dev_rows else None),
        "holdout_lock": "passed", "smoke": smoke, "efficiency": efficiency, "resume": {"resumed": result.get("resumed"), "checkpoints_written": result.get("checkpoints")},
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("variant", "val_accuracy", "parameters", "dev_eval")}, indent=1), flush=True)
    if checkpointer is not None and not args.keep_checkpoints:
        checkpointer.clear()  # the weights and the manifest are written: the checkpoints have done their job
    del model
    gc.collect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
