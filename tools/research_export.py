#!/usr/bin/env python3
"""Export and compress a trained MicroMoE: Kaggle kernel output -> verified weights -> GGUF (float32) -> quantised GGUF files.

    python tools/research_export.py run --task T-301-micromoe-upcycling --models models --work kout --out out --exp EXP-007 --label export-t301 --run 123 \
        --quant q8_0,q4_k_m,iq4_xs

  1 fetch + verify  exactly as tools/research_import.py (a folder that fails a check is not exported)
  2 export          research/moe/export_gguf.py: architecture "llama" with experts, the tokenizer copied from the published GGUF of the same base
  3 parity          the exported float32 file against PyTorch on the preview questions: the same last-position logits (largest difference, argmax) -
                    the decision the model would make is only comparable between formats when this holds
  4 quantise        llama.cpp's own quantiser (llama_model_quantize of the pinned llama-cpp-python) for every requested type; a type that fails is
                    recorded with its reason, the others go on
  5 list            models/<label>-<type>.gguf and models/meta_<label>-<type>.json (what tools/research_result.py reads), and one result file with sizes

The development-set measurement of the files (accuracy, speed, memory) is done by the workflow with the same commands as every other GGUF of the table
(research/bench_research.py, tools/research_speed.py), so a trained model is ranked with the same ruler as Qwen and Ministral.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "research" / "moe"))
sys.path.insert(0, str(ROOT / "runner"))
sys.path.insert(0, str(ROOT))

import research_import as ri  # noqa: E402

#: llama.cpp file types (enum llama_ftype). A name here is a type this tool will ask the quantiser for; the quantiser decides whether it can.
FTYPES = {"f16": 1, "q8_0": 7, "q5_k_m": 17, "q4_k_m": 15, "q4_k_s": 14, "q3_k_m": 12, "iq4_xs": 30, "iq3_m": 27, "iq3_xs": 22}
#: The published GGUF whose tokenizer entries are copied into the export (the same base model, same tokenizer).
TOKENIZER_SOURCES = {"Qwen/Qwen2.5-0.5B-Instruct": ("Qwen/Qwen2.5-0.5B-Instruct-GGUF", "qwen2.5-0.5b-instruct-q8_0.gguf"),
                     "Qwen/Qwen2.5-1.5B-Instruct": ("Qwen/Qwen2.5-1.5B-Instruct-GGUF", "qwen2.5-1.5b-instruct-q6_k.gguf")}
PARITY_ARGMAX_MIN = 1.0       # the best token must be the same at every compared position
PARITY_REL_MAX = 1e-3         # largest logit difference relative to the largest logit


def parse_quant(text: str) -> list[str]:
    names = [n.strip().lower() for n in text.split(",") if n.strip()]
    unknown = [n for n in names if n not in FTYPES]
    if unknown or len(set(names)) != len(names):
        raise SystemExit(f"quantisation types must be unique and one of {sorted(FTYPES)}; got {names}")
    return names


def quantise(src: Path, dst: Path, name: str) -> dict:
    """One file type with llama.cpp's quantiser. Never raises: the reason of a failure is the result."""
    try:
        import llama_cpp

        params = llama_cpp.llama_model_quantize_default_params()
        params.ftype = FTYPES[name]
        params.nthread = os.cpu_count() or 2
        code = llama_cpp.llama_model_quantize(str(src).encode(), str(dst).encode(), ctypes.byref(params))
    except Exception as exc:  # noqa: BLE001
        return {"type": name, "ok": False, "reason": f"{type(exc).__name__}: {str(exc)[:200]}"}
    if code != 0 or not dst.is_file():
        return {"type": name, "ok": False, "reason": f"llama_model_quantize returned {code}"}
    return {"type": name, "ok": True, "bytes": dst.stat().st_size, "file": dst.name}


def parity(model, tok, gguf_path: Path, base: str, questions: list[str]) -> dict:
    """Last-position logits of the exported float32 file against PyTorch on real prompts (the benchmark's question format)."""
    import torch
    from llama_cpp import Llama

    import bench

    system = bench.PROMPTS[bench.prompt_for(base)]
    llm = Llama(model_path=str(gguf_path), n_ctx=1024, n_batch=512, n_threads=os.cpu_count() or 2, logits_all=True, seed=0, verbose=False)
    worst_abs = worst_rel = 0.0
    agree = 0
    for text in questions:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": f'Question: "{text}"'}]
        prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True) + '{"intent": '
        ids = tok(prompt, add_special_tokens=False)["input_ids"]
        with torch.no_grad():
            want = model(input_ids=torch.tensor([ids])).logits[0, -1].float().numpy()
        llm.reset()
        llm.eval(ids)
        got = llm.scores[len(ids) - 1].astype("float32")
        diff = abs(got - want)
        worst_abs = max(worst_abs, float(diff.max()))
        worst_rel = max(worst_rel, float(diff.max() / (abs(want).max() + 1e-9)))
        agree += int(got.argmax() == want.argmax())
    n = len(questions)
    return {"questions": n, "argmax_agree": agree, "max_abs_diff": worst_abs, "max_rel_diff": worst_rel,
            "passed": n > 0 and agree / n >= PARITY_ARGMAX_MIN and worst_rel < PARITY_REL_MAX}


def tokenizer_source(base: str) -> dict:
    """Download the published GGUF whose tokenizer is copied; the commit is recorded (it is not pinned in the catalogue yet)."""
    from huggingface_hub import HfApi, hf_hub_download

    repo, file = TOKENIZER_SOURCES[base]
    commit = HfApi().model_info(repo).sha
    path = Path(hf_hub_download(repo, file, revision=commit, local_dir="tokenizer_src"))
    return {"repo": repo, "file": file, "commit": commit, "path": path}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--task", required=True)
    r.add_argument("--own-task", default="")
    r.add_argument("--models", type=Path, default=Path("models"))
    r.add_argument("--work", type=Path, default=Path("kout"))
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--exp", required=True)
    r.add_argument("--label", required=True)
    r.add_argument("--run", required=True)
    r.add_argument("--quant", default="q8_0,q4_k_m")
    a = p.parse_args(argv)
    quants = parse_quant(a.quant)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    a.out.mkdir(parents=True, exist_ok=True)
    doc: dict = {"experiment": a.exp, "label": a.label, "kind": "export and compression of trained MicroMoE weights (CPU runner); sizes and parity here, accuracy and speed in the GGUF measurements of the same run",
                 "measured_at": now, "workflow_run": a.run, "code_commit": os.environ.get("GITHUB_SHA"), "task": a.own_task or a.task, "decision": None, "speed": None}
    path = a.out / f"{a.exp}_{a.label}_{a.run}.json"

    def finish(code: int, **more) -> int:
        doc["model_export"] = more
        path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in more.items() if k in ("stage", "reason", "parity", "quantised", "float32")}, ensure_ascii=False))
        return code

    source = ri.kernel_of(a.task)
    if source is None:
        return finish(2, stage="find", reason=f"no GPU result with a kernel for {a.task}")
    fetched = ri.fetch(source["kernel"], a.work)
    if not fetched["ok"]:
        return finish(1, stage="fetch", reason=fetched["stderr_tail"] or "nothing came back", kernel=source["kernel"])
    folder = ri.weights_folder(a.task, a.work)
    report = ri.verify(folder, source)
    if not report["ok"]:
        return finish(1, stage="verify", reason="verification failed", checks={c["name"]: c["status"] for c in report["checks"]})
    if report["kind"] != "micromoe":
        return finish(1, stage="export", reason=f"export of a {report['kind']} adapter is not implemented here (a MicroMoE only)")
    if report["base"] not in TOKENIZER_SOURCES:
        return finish(1, stage="export", reason=f"no published GGUF with the tokenizer of {report['base']} is named in TOKENIZER_SOURCES")
    import export_gguf
    import reference_infer as rinfer

    tk = tokenizer_source(report["base"])
    model, tok, _state, cfg = rinfer.load_model(report["base"], micromoe_dir=folder / report["weights_dir"], device="cpu", verify=False)
    a.models.mkdir(parents=True, exist_ok=True)
    f32 = a.models / f"{a.label}-f32.gguf"
    try:
        info = export_gguf.export(model, f32, experts=cfg["experts"], topk=cfg["topk"], tokenizer=export_gguf.copy_tokenizer_from(tk["path"]), name=a.label)
    except Exception as exc:  # noqa: BLE001  (the reason is the result)
        return finish(1, stage="export", reason=f"{type(exc).__name__}: {str(exc)[:300]}")
    try:
        par = parity(model, tok, f32, report["base"], [i["text"] for i in ri.questions()])
    except Exception as exc:  # noqa: BLE001
        return finish(1, stage="parity", reason=f"{type(exc).__name__}: {str(exc)[:300]}", float32=info)
    if not par["passed"]:
        return finish(1, stage="parity", reason="the exported file does not reproduce PyTorch; no quantised file is made from it", parity=par, float32=info)
    files = [{"type": "f32", "file": f32.name, "bytes": f32.stat().st_size}]
    quantised = []
    for name in quants:
        out = a.models / f"{a.label}-{name}.gguf"
        res = quantise(f32, out, name)
        quantised.append(res)
        if res["ok"]:
            files.append({"type": name, "file": out.name, "bytes": res["bytes"]})
    listing = []
    for f in files:
        full = a.models / f["file"]
        meta = {"repo": f"kaggle:{source['kernel']}", "file": f["file"], "revision": "kernel output", "commit": report.get("training_commit"),
                "sha256": ri.sha256_file(full), "size_bytes": f["bytes"], "path": str(full), "derived_from": {"task": a.task, "base": report["base"],
                "base_revision": report["base_revision"], "tokenizer": {k: tk[k] for k in ("repo", "file", "commit")}}}
        label = re.sub(r"[^a-z0-9.-]+", "-", f["file"].removesuffix(".gguf").lower())
        (Path(".") / f"meta_{label}.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
        listing.append({"label": label, **f})
    return finish(0 if any(q["ok"] for q in quantised) else 1, stage="done", float32=info, parity=par, quantised=quantised, files=listing,
                  licence_note="derived from Qwen/Qwen2.5-0.5B-Instruct (Apache-2.0) and the synthetic training data of this repository")


if __name__ == "__main__":
    sys.exit(main())
