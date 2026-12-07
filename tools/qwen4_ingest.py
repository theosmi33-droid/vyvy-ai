#!/usr/bin/env python3
"""Qwen4-35B-A3B shard by shard onto a GitHub runner: keep what a Vyvy student can start from, measure the experts, drop the rest.

The full checkpoint (113.7 GB bf16, 33 shards) fits neither into a git repository nor into one runner's disk, so no shard is kept. Each shard is downloaded
(checked against the SHA-256 that the Hugging Face API publishes), its tensors are sorted, and the shard is deleted before the next one:

  backbone  every dense text tensor (attention, Gated DeltaNet, hyper-connections, routers, shared experts, embeddings, norms, lm_head), unchanged bf16 bytes
  experts   the K routed experts per layer that the selection keeps (fused tensors sliced along the expert axis, bytes unchanged)
  stats     per layer: Frobenius norm of every expert and the cosine similarity matrix of all 256 experts (float16) - the data-free basis for merging or pruning
  dropped   vision tower, MTP layer, n-gram embeddings and PLE (20.5 B parameters that only work together with the n-gram lookup of the full model)

The selection here is by weight norm. That is a placeholder, not a quality claim: which experts matter for German office text only a calibration on real
text with the router can show (a separate experiment). Only numpy is needed: safetensors is read and written by hand.

    python tools/qwen4_ingest.py --out out --group 0 --groups 3 [--keep-experts 16] [--limit-shards 1]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import struct
import time
import urllib.request
from pathlib import Path

import numpy as np

import hf_preflight

REPO = "Qwen/Qwen4-35B-A3B"
DROP = re.compile(r"visual|vision|\.mtp\b|^mtp|ngram_|\.ple\.")
EXPERT = re.compile(r"layers\.(\d+)\.mlp\.experts\.(gate_up_proj|down_proj)$")
DTYPES = {"BF16": np.uint16, "F16": np.float16, "F32": np.float32, "I64": np.int64, "I32": np.int32, "U8": np.uint8, "BOOL": np.bool_}


def classify(name: str) -> str:
    if DROP.search(name):
        return "drop"
    return "expert" if EXPERT.search(name) else "backbone"


def read_header(path: Path) -> tuple[dict, int]:
    with path.open("rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        return json.loads(f.read(n)), 8 + n


def read_raw(path: Path, base: int, meta: dict) -> memoryview:
    a, b = meta["data_offsets"]
    with path.open("rb") as f:
        f.seek(base + a)
        return memoryview(bytearray(f.read(b - a)))


def write_safetensors(path: Path, tensors: dict[str, tuple[str, list[int], bytes]]) -> int:
    """tensors: name -> (dtype string of safetensors, shape, raw bytes)."""
    header, off = {}, 0
    for name, (dt, shape, raw) in tensors.items():
        header[name] = {"dtype": dt, "shape": shape, "data_offsets": [off, off + len(raw)]}
        off += len(raw)
    blob = json.dumps(header, separators=(",", ":")).encode()
    blob += b" " * (-len(blob) % 8)
    with path.open("wb") as f:
        f.write(struct.pack("<Q", len(blob)))
        f.write(blob)
        for _, _, raw in tensors.values():
            f.write(raw)
    return 8 + len(blob) + off


def bf16_to_f32(u16: np.ndarray) -> np.ndarray:
    return (u16.astype(np.uint32) << 16).view(np.float32)


def expert_stats(raw: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """raw: uint16 bf16 bits [experts, ...]. Returns (norms [E] float32, cosine [E, E] float16). One expert at a time, so memory stays near one float32 copy."""
    e = raw.shape[0]
    x = np.empty((e, int(np.prod(raw.shape[1:]))), dtype=np.float32)
    for i in range(e):
        x[i] = bf16_to_f32(raw[i].reshape(-1))
    norms = np.linalg.norm(x, axis=1)
    x /= np.maximum(norms, 1e-12)[:, None]
    return norms.astype(np.float32), (x @ x.T).astype(np.float16)


def select_experts(norms: dict[str, np.ndarray], keep: int) -> list[int]:
    """Placeholder selection: the experts with the largest summed norm of their two fused tensors (gate_up and down)."""
    total = sum(norms.values())
    return sorted(int(i) for i in np.argsort(-total)[:keep])


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 24):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, size: int, expect_sha: str | None, tries: int = 4) -> None:
    for attempt in range(tries):
        have = dest.stat().st_size if dest.exists() else 0
        if have > size:
            dest.unlink()
            have = 0
        if have < size:
            req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
            try:
                with urllib.request.urlopen(req, timeout=120) as r, dest.open("ab" if have else "wb") as f:
                    while chunk := r.read(1 << 22):
                        f.write(chunk)
            except OSError:
                time.sleep(5 * (attempt + 1))
                continue
        if dest.stat().st_size == size and (expect_sha is None or sha256_of(dest) == expect_sha):
            return
        dest.unlink(missing_ok=True)
    raise RuntimeError(f"{dest.name}: download not complete or SHA-256 differs after {tries} tries")


def fetch_json(url: str):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read())


def process_shard(path: Path, out: Path, name: str, keep: int) -> dict:
    return process_shards([path], out, name, keep)


def process_shards(paths: list[Path], out: Path, name: str, keep: int, *, write_backbone: bool = True) -> dict:
    """One or several shards as one unit. Several are needed when the two fused expert tensors of a layer (gate_up and down) lie in neighbouring shards:
    the kept expert indices must come from both, so both must be seen together (layer 0 of Qwen4: shards 11 and 12)."""
    backbone: dict = {}
    experts: dict[str, np.ndarray] = {}
    dropped = tensors = 0
    for path in paths:
        header, base = read_header(path)
        header.pop("__metadata__", None)
        tensors += len(header)
        for tname, meta in header.items():
            kind = classify(tname)
            nbytes = meta["data_offsets"][1] - meta["data_offsets"][0]
            if kind == "drop":
                dropped += nbytes
            elif kind == "backbone":
                backbone[tname] = (meta["dtype"], meta["shape"], bytes(read_raw(path, base, meta)))
            else:
                assert meta["dtype"] == "BF16", f"{tname}: expert tensors are expected in bf16"
                experts[tname] = np.frombuffer(read_raw(path, base, meta), dtype=np.uint16).reshape(meta["shape"])
    stats, kept_idx, kept_tensors = {}, {}, {}
    by_layer: dict[str, dict[str, str]] = {}
    for tname in experts:
        layer, which = EXPERT.search(tname).groups()
        by_layer.setdefault(layer, {})[which] = tname
    incomplete = sorted(layer for layer, parts in by_layer.items() if len(parts) != 2)
    for layer, parts in sorted(by_layer.items(), key=lambda kv: int(kv[0])):
        norms = {}
        for which, tname in parts.items():
            n, cos = expert_stats(experts[tname])
            norms[which] = n
            stats[f"L{layer}.{which}.norms"], stats[f"L{layer}.{which}.cos"] = n, cos
        if len(parts) == 2:
            idx = select_experts(norms, keep)
            kept_idx[layer] = idx
            for tname in parts.values():
                raw = np.ascontiguousarray(experts[tname][idx])
                kept_tensors[tname] = ("BF16", list(raw.shape), raw.tobytes())
    if not write_backbone:
        backbone = {}  # the backbone tensors of these shards are already in the parts of the normal run
    sizes = {"backbone_bytes": write_safetensors(out / f"{name}.backbone.safetensors", backbone) if backbone else 0,
             "experts_bytes": write_safetensors(out / f"{name}.experts.safetensors", kept_tensors) if kept_tensors else 0}
    if stats:
        np.savez_compressed(out / f"{name}.stats.npz", **stats)
    return {"shard": name, "tensors": tensors, "backbone": sorted(backbone), "dropped_bytes": dropped, "kept_experts": kept_idx,
            "expert_layers": sorted(int(k) for k in by_layer), "incomplete_layers": incomplete, **sizes}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=REPO)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--work", type=Path, default=Path("work"))
    p.add_argument("--group", type=int, default=0)
    p.add_argument("--groups", type=int, default=1)
    p.add_argument("--keep-experts", type=int, default=16)
    p.add_argument("--max-shard-bytes", type=int, default=4_500_000_000, help="one shard at a time; the largest of Qwen4 is 3.99 GB")
    p.add_argument("--joint", default="", help="comma-separated shard file names processed together as one unit (a layer whose two expert tensors lie in different shards)")
    p.add_argument("--limit-shards", type=int, default=0, help="test: only the first N shards of this group")
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    a.work.mkdir(parents=True, exist_ok=True)
    info = fetch_json(f"https://huggingface.co/api/models/{a.repo}?blobs=true")
    revision = info["sha"]
    base = f"https://huggingface.co/{a.repo}/resolve/{revision}/"  # the pinned commit, never "main"
    files = {s["rfilename"]: s for s in info["siblings"]}
    shards = sorted({v for v in fetch_json(base + "model.safetensors.index.json")["weight_map"].values()})
    mine = [s for i, s in enumerate(shards) if i % a.groups == a.group]
    joint = [x for x in a.joint.split(",") if x]
    if joint:
        unknown = [x for x in joint if x not in shards]
        if unknown:
            raise SystemExit(f"unknown shards: {unknown}")
        mine = []
    if a.limit_shards:
        mine = mine[: a.limit_shards]
    report = {"repo": a.repo, "revision": revision, "group": a.group, "groups": a.groups, "keep_experts": a.keep_experts,
              "selection": "weight norm (placeholder, not a quality claim)", "shards": []}
    for s in mine:
        meta = files[s]
        dest = a.work / s
        plan = hf_preflight.plan_download(info["siblings"], [s], revision=revision, free_disk=shutil.disk_usage(a.work).free, byte_budget=a.max_shard_bytes)
        if not plan["ok"]:
            raise SystemExit(f"{s}: refused before the download: {plan['why']}")
        t0 = time.time()
        download(base + s, dest, meta["size"], (meta.get("lfs") or {}).get("sha256"))
        t1 = time.time()
        res = process_shard(dest, a.out, s.removesuffix(".safetensors"), a.keep_experts)
        res.update(sha256=(meta.get("lfs") or {}).get("sha256"), size=meta["size"], download_s=round(t1 - t0, 1), process_s=round(time.time() - t1, 1))
        report["shards"].append(res)
        dest.unlink()
        print(f"{s}: backbone {res['backbone_bytes'] / 1e9:.2f} GB, experts {res['experts_bytes'] / 1e9:.2f} GB, dropped {res['dropped_bytes'] / 1e9:.2f} GB, "
              f"{res['download_s']} s download, {res['process_s']} s processing", flush=True)
    if joint:
        paths = []
        for s in joint:
            plan = hf_preflight.plan_download(info["siblings"], [s], revision=revision, free_disk=shutil.disk_usage(a.work).free, byte_budget=a.max_shard_bytes * len(joint))
            if not plan["ok"]:
                raise SystemExit(f"{s}: refused before the download: {plan['why']}")
            download(base + s, a.work / s, files[s]["size"], (files[s].get("lfs") or {}).get("sha256"))
            paths.append(a.work / s)
        res = process_shards(paths, a.out, "joint-" + "-".join(x.split("-")[1] for x in joint), a.keep_experts, write_backbone=False)
        res.update(sha256={x: (files[x].get("lfs") or {}).get("sha256") for x in joint}, size=sum(files[x]["size"] for x in joint))
        report["shards"].append(res)
        for pth in paths:
            pth.unlink()
        print(f"joint {joint}: kept layers {sorted(res['kept_experts'])}, incomplete {res['incomplete_layers']}", flush=True)
    (a.out / f"manifest-group{a.group}.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
