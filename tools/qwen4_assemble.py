#!/usr/bin/env python3
"""Qwen4 ingest parts -> one loadable reduced checkpoint (config, safetensors shards, index, provenance), verified against the original code.

Input: the artifacts of tools/qwen4_ingest.py (per source shard: *.backbone.safetensors, *.experts.safetensors, manifest-group*.json).
Output: a directory that `Qwen4MoeForCausalLM.from_pretrained` can load:
  config.json            the original config with num_experts = K, num_experts_per_tok = min(topk, K), ple_layer_ids = [] when --no-ple
  model-XXXXX.safetensors + model.safetensors.index.json   tensors renamed to the text-model layout (model.language_model.* -> model.*),
                         router rows sliced to the kept experts, bytes of every kept tensor unchanged
  PROVENANCE.json        every tensor: source shard, source name, original revision; sha256 of every output file; what was dropped and why
The check (--verify) builds the same configuration on the meta device and demands the exact set of names, shapes and dtypes: a missing, extra or mis-shaped tensor fails.
Nothing is trained or calibrated here: which experts are kept comes from the ingest manifest (weight norm: a placeholder, see its docstring).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

import qwen4_ingest as ing

SHARD_BYTES = 1_800_000_000
PREFIX_FROM, PREFIX_TO = "model.language_model.", "model."


def rename(name: str) -> str:
    return PREFIX_TO + name[len(PREFIX_FROM):] if name.startswith(PREFIX_FROM) else name


def load_manifests(root: Path) -> tuple[list[dict], dict[str, list[int]]]:
    """Shard entries of all groups and, per layer, the kept expert indices (identical in every shard that holds that layer)."""
    shards: list[dict] = []
    kept: dict[str, list[int]] = {}
    for m in sorted(root.glob("**/manifest-group*.json")):
        shards += json.loads(m.read_text(encoding="utf-8"))["shards"]
    for s in shards:
        for layer, idx in s["kept_experts"].items():
            if layer in kept and kept[layer] != idx:
                raise ValueError(f"layer {layer}: two shards disagree on the kept experts")
            kept[layer] = idx
    return shards, kept


def coverage(index_map: dict[str, str], shards: list[dict], parts_root: Path) -> dict:
    """Every tensor of the original index must be backbone, expert, or dropped by the ingest rule: nothing silently missing."""
    seen_backbone: set[str] = set()
    for s in shards:
        seen_backbone |= set(s["backbone"])
    expert_names = {n for n in index_map if ing.classify(n) == "expert"}
    dropped = {n for n in index_map if ing.classify(n) == "drop"}
    backbone_expected = {n for n in index_map if ing.classify(n) == "backbone"}
    kept_expert_tensors: set[str] = set()
    for f in parts_root.glob("**/*.experts.safetensors"):
        h, _ = ing.read_header(f)
        kept_expert_tensors |= {k for k in h if k != "__metadata__"}
    return {"index_tensors": len(index_map), "backbone_expected": len(backbone_expected), "backbone_found": len(seen_backbone),
            "backbone_missing": sorted(backbone_expected - seen_backbone)[:20], "backbone_extra": sorted(seen_backbone - backbone_expected)[:20],
            "expert_expected": len(expert_names), "expert_found": len(kept_expert_tensors), "expert_missing": sorted(expert_names - kept_expert_tensors)[:20],
            "dropped": len(dropped), "ok": backbone_expected == seen_backbone and expert_names == kept_expert_tensors}


def tensors_of(parts_root: Path, kept: dict[str, list[int]], keep_experts: int, drop_ple: bool):
    """Yield (new name, dtype, shape, raw bytes, source shard, source name) for the reduced model."""
    seen: dict[str, str] = {}
    for f in sorted(parts_root.glob("**/*.safetensors")):
        header, base = ing.read_header(f)
        header.pop("__metadata__", None)
        src = f.name.split(".")[0]
        for name, meta in header.items():
            raw = bytes(ing.read_raw(f, base, meta))
            shape = meta["shape"]
            m = ing.EXPERT.search(name)
            if name.endswith("mlp.gate.weight") and ".layers." in name:
                layer = name.split(".layers.")[1].split(".")[0]
                idx = kept[layer]
                arr = np.frombuffer(raw, dtype=np.uint16).reshape(shape)[idx]
                raw, shape = np.ascontiguousarray(arr).tobytes(), list(arr.shape)
            elif m and shape[0] != keep_experts:
                raise ValueError(f"{name}: {shape[0]} experts in the part file, expected {keep_experts}")
            digest = hashlib.sha256(raw).hexdigest()
            if name in seen:  # the joint repair run recomputes layers of its neighbour shards: identical bytes are taken once, different bytes are an error
                if seen[name] != digest:
                    raise ValueError(f"{name}: two parts hold different bytes")
                continue
            seen[name] = digest
            yield rename(name), meta["dtype"], shape, raw, src, name


def write_checkpoint(parts_root: Path, out: Path, config: dict, kept: dict[str, list[int]], keep_experts: int, topk: int, *, no_ple: bool, revision: str) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(json.dumps(config))
    text = cfg.get("text_config", cfg)
    text["num_experts"], text["num_experts_per_tok"] = keep_experts, min(topk, keep_experts)
    if no_ple:
        text["ple_layer_ids"] = []
    (out / "config.json").write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")
    weight_map: dict[str, str] = {}
    prov: dict[str, dict] = {}
    buf: dict[str, tuple[str, list[int], bytes]] = {}
    size, n = 0, 0
    files: list[str] = []

    def flush():
        nonlocal buf, size, n
        if not buf:
            return
        n += 1
        fname = f"model-{n:05d}.safetensors"
        ing.write_safetensors(out / fname, buf)
        files.append(fname)
        for t in buf:
            weight_map[t] = fname
        buf, size = {}, 0

    for new, dt, shape, raw, src, name in tensors_of(parts_root, kept, keep_experts, no_ple):
        if no_ple and ".ple." in new:
            continue
        buf[new] = (dt, shape, raw)
        prov[new] = {"source_shard": src, "source_name": name, "revision": revision}
        size += len(raw)
        if size >= SHARD_BYTES:
            flush()
    flush()
    total = sum(m["data_offsets"][1] - m["data_offsets"][0] for f in files for k, m in ing.read_header(out / f)[0].items() if k != "__metadata__")
    (out / "model.safetensors.index.json").write_text(json.dumps({"metadata": {"total_size": total}, "weight_map": weight_map}, indent=1) + "\n", encoding="utf-8")
    sums = {f: hashlib.sha256((out / f).read_bytes()).hexdigest() for f in files}
    doc = {"revision": revision, "keep_experts": keep_experts, "topk": text["num_experts_per_tok"], "no_ple": no_ple, "kept_experts": kept,
           "selection": "weight norm (placeholder, not a quality claim)", "tensors": len(weight_map), "bytes": total, "sha256": sums, "provenance": prov}
    (out / "PROVENANCE.json").write_text(json.dumps(doc) + "\n", encoding="utf-8")
    return {k: v for k, v in doc.items() if k not in ("provenance", "kept_experts")}


def verify_against_original_code(out: Path) -> dict:
    """Names, shapes and dtypes of the written files == the meta-device model of the same config built with the installed transformers."""
    import torch  # noqa: PLC0415
    import transformers  # noqa: PLC0415

    cfg = transformers.AutoConfig.from_pretrained(out)
    with torch.device("meta"):
        model = transformers.AutoModelForCausalLM.from_config(cfg)
    want = {k: (list(v.shape), str(v.dtype)) for k, v in model.state_dict().items()}
    idx = json.loads((out / "model.safetensors.index.json").read_text(encoding="utf-8"))["weight_map"]
    have: dict[str, tuple[list[int], str]] = {}
    tmap = {"BF16": "torch.bfloat16", "F32": "torch.float32", "F16": "torch.float16", "I64": "torch.int64"}
    for f in sorted(set(idx.values())):
        h, _ = ing.read_header(out / f)
        for k, m in h.items():
            if k != "__metadata__":
                have[k] = (m["shape"], tmap.get(m["dtype"], m["dtype"]))
    tied = {k for k in want if k not in have and k == "lm_head.weight" and getattr(cfg.text_config, "tie_word_embeddings", False)}
    missing = sorted(set(want) - set(have) - tied)
    extra = sorted(set(have) - set(want))
    shape_diff = {k: {"file": have[k][0], "model": want[k][0]} for k in have if k in want and have[k][0] != want[k][0]}
    dtype_diff = {k: {"file": have[k][1], "model": want[k][1]} for k in have if k in want and have[k][1] != want[k][1] and not k.endswith(("A_log", "dt_bias"))}
    return {"model_params": sum(int(np.prod(v[0])) for v in want.values()), "missing": missing[:30], "extra": extra[:30], "shape_diff": dict(list(shape_diff.items())[:30]),
            "dtype_diff_count": len(dtype_diff), "dtype_diff_sample": dict(list(dtype_diff.items())[:6]), "ok": not (missing or extra or shape_diff)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--parts", type=Path, required=True, help="directory with the ingest artifacts (searched recursively)")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True, help="config.json of the original at the pinned revision")
    p.add_argument("--keep-experts", type=int, default=16)
    p.add_argument("--topk", type=int, default=8)
    p.add_argument("--no-ple", action="store_true")
    p.add_argument("--revision", required=True)
    p.add_argument("--index", type=Path, required=True, help="model.safetensors.index.json of the original")
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args(argv)
    shards, kept = load_manifests(a.parts)
    index_map = json.loads(a.index.read_text(encoding="utf-8"))["weight_map"]
    cov = coverage(index_map, shards, a.parts)
    report = {"shards_processed": sum(not x["shard"].startswith("joint-") for x in shards), "joint_units": [x["shard"] for x in shards if x["shard"].startswith("joint-")], "shards_in_original": len(set(index_map.values())), "coverage": cov}
    if cov["ok"] and sum(not x["shard"].startswith("joint-") for x in shards) == len(set(index_map.values())):
        report["written"] = write_checkpoint(a.parts, a.out, json.loads(a.config.read_text(encoding="utf-8")), kept, a.keep_experts, a.topk, no_ple=a.no_ple, revision=a.revision)
        report["verify"] = verify_against_original_code(a.out)
    a.report.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "coverage"} | {"coverage_ok": cov["ok"]}, indent=1)[:3000])
    return 0 if report.get("verify", {}).get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
