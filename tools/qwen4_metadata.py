#!/usr/bin/env python3
"""Metadata-first import of Qwen4: revisions, files, checksums, licence, config, runtime support. No weight file is fetched.

Reads the Hugging Face API (listing with sizes and LFS SHA-256), the LICENSE text (first lines), config.json, the transformers and llama.cpp sources through
the GitHub API, and, with --probe, builds the model on the `meta` device from the pinned config with the installed transformers (no tensor is allocated),
which yields the parameter count of the real modelling code to compare with the count from the safetensors headers (research/qwen4_budget.py).

    python tools/qwen4_metadata.py --out research/reports/QWEN4_METADATA.json [--probe]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import urllib.request
from pathlib import Path

HF = "https://huggingface.co"
SOURCES = {"original": "Qwen/Qwen4-35B-A3B", "fp8": "Qwen/Qwen4-35B-A3B-FP8", "gguf": "ggml-org/Qwen4-35B-A3B-GGUF"}
BLOG = "https://huggingface.co/blog/qwen4"


def get(url: str, rng: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"Range": rng} if rng else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def gh(path: str):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    return json.loads(out.stdout) if out.returncode == 0 and out.stdout.strip() else None


def repo_facts(repo: str) -> dict:
    d = json.loads(get(f"{HF}/api/models/{repo}?blobs=true"))
    sib = d["siblings"]
    has_file = any(s["rfilename"] == "LICENSE" for s in sib)
    lic = get(f"{HF}/{repo}/resolve/{d['sha']}/LICENSE", "bytes=0-400").decode("utf-8", "replace") if has_file else ""
    return {"repo": repo, "revision": d["sha"], "last_modified": d.get("lastModified"), "license_tag": (d.get("cardData") or {}).get("license"),
            "license_file_head": " ".join(lic.split())[:160] or None, "license_file_present": has_file, "license_is_apache2": "Apache License" in lic and "Version 2.0" in lic,
            "tags": d.get("tags"), "files": len(sib), "total_bytes": sum(s.get("size") or 0 for s in sib),
            "listing": [{"file": s["rfilename"], "bytes": s.get("size"), "sha256": (s.get("lfs") or {}).get("sha256")} for s in sib],
            "gguf": {k: v for k, v in (d.get("gguf") or {}).items() if k not in ("chat_template",)}}


def quant_table(listing: list[dict]) -> dict[str, dict]:
    """GGUF files grouped by quantisation (split files summed); the first split carries only the header."""
    out: dict[str, dict] = {}
    for f in listing:
        m = re.match(r"(?:(mtp|mmproj)-)?Qwen4-35B-A3B-?(.*?)(?:-\d{5}-of-\d{5})?\.gguf$", f["file"])
        if not m:
            continue
        key = f"{m.group(1) or 'text'}:{m.group(2) or 'default'}"
        e = out.setdefault(key, {"files": [], "bytes": 0})
        e["files"].append(f["file"])
        e["bytes"] += f["bytes"] or 0
    return out


def config_summary(repo: str, rev: str) -> dict:
    cfg = json.loads(get(f"{HF}/{repo}/resolve/{rev}/config.json"))
    t = cfg.get("text_config", cfg)
    keep = ("model_type", "num_hidden_layers", "hidden_size", "num_experts", "num_experts_per_tok", "moe_intermediate_size", "shared_expert_intermediate_size",
            "vocab_size", "full_attention_interval", "ngram_size", "mtp_num_hidden_layers", "max_position_embeddings", "num_attention_heads", "num_key_value_heads", "head_dim")
    return {"model_type": cfg.get("model_type"), "architectures": cfg.get("architectures"), "text": {k: t[k] for k in keep if k in t}, "keys_of_text_config": sorted(t)}


def runtime_support() -> dict:
    out: dict = {}
    rel = gh("repos/huggingface/transformers/releases/latest") or {}
    out["transformers_latest_release"] = {"tag": rel.get("tag_name"), "published": rel.get("published_at")}
    for d in ("qwen4", "qwen4_exp", "qwen4_moe"):
        c = gh(f"repos/huggingface/transformers/commits?path=src/transformers/models/{d}&per_page=1")
        out[f"transformers_{d}"] = {"present": bool(c), "last_commit": c[0]["sha"] if c else None, "date": c[0]["commit"]["author"]["date"] if c else None}
    commits = gh("repos/ggml-org/llama.cpp/commits?path=src/models/qwen4exp.cpp&per_page=100") or []
    first = commits[-1] if commits else None
    rels = gh("repos/ggml-org/llama.cpp/releases?per_page=30") or []
    first_date = first["commit"]["author"]["date"] if first else None
    covered = bool(rels) and first_date is not None and min(r["published_at"] for r in rels) <= first_date  # the listing reaches back to the first commit
    after = sorted((r for r in rels if covered and r["published_at"] >= first_date), key=lambda r: r["published_at"])
    out["llama_cpp"] = {"architecture": "qwen4exp", "first_commit": first["sha"] if first else None, "first_commit_date": first_date,
                        "first_release_after": after[0]["tag_name"] if after else None, "latest_release": rels[0]["tag_name"] if rels else None,
                        "latest_release_date": rels[0]["published_at"] if rels else None}
    head = gh("repos/QwenLM/qwen4/commits?per_page=1")
    out["qwenlm_qwen4_repo"] = {"head": head[0]["sha"] if head else None, "files": [x["path"] for x in (gh("repos/QwenLM/qwen4/git/trees/HEAD") or {}).get("tree", [])],
                                "note": "README and tech report only: the modelling code is in transformers (qwen4, qwen4_exp, qwen4_moe) and llama.cpp (qwen4exp)"}
    return out


def probe_meta_model(repo: str, rev: str) -> dict:
    """Build the model on the meta device from the pinned config: parameter count of the real code, per top-level group, no weight allocated."""
    import torch  # noqa: PLC0415
    import transformers  # noqa: PLC0415

    cfg = transformers.AutoConfig.from_pretrained(repo, revision=rev)
    with torch.device("meta"):  # every parameter and buffer created in the constructor lands on the meta device: no memory
        model = transformers.AutoModelForCausalLM.from_config(cfg)
    groups: dict[str, int] = {}
    kinds: dict[str, int] = {}
    for n, p in model.named_parameters():
        k = ".".join(re.sub(r"\.\d+\.", ".N.", n).split(".")[:5])
        groups[k] = groups.get(k, 0) + p.numel()
    for _, m in model.named_modules():
        kinds[type(m).__name__] = kinds.get(type(m).__name__, 0) + 1
    return {"transformers": transformers.__version__, "torch": torch.__version__, "model_class": type(model).__name__,
            "total_params": sum(p.numel() for p in model.parameters()), "modules": dict(sorted(kinds.items(), key=lambda kv: -kv[1])[:40]),
            "param_groups": dict(sorted(groups.items(), key=lambda kv: -kv[1])[:30])}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--probe", action="store_true", help="meta-device model build with the installed transformers (needs torch, accelerate)")
    a = p.parse_args(argv)
    doc: dict = {"read_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "blog": BLOG, "sources": {}}
    for key, repo in SOURCES.items():
        doc["sources"][key] = repo_facts(repo)
    doc["config"] = config_summary(SOURCES["original"], doc["sources"]["original"]["revision"])
    doc["gguf_quantisations"] = quant_table(doc["sources"]["gguf"]["listing"])
    doc["runtime"] = runtime_support()
    if a.probe:
        try:
            doc["meta_probe"] = probe_meta_model(SOURCES["original"], doc["sources"]["original"]["revision"])
        except Exception as e:  # noqa: BLE001  the failure is a result
            doc["meta_probe"] = {"error": f"{type(e).__name__}: {str(e)[:400]}"}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    s = doc["sources"]
    print(json.dumps({k: {"revision": v["revision"], "files": v["files"], "gb": round(v["total_bytes"] / 1e9, 1), "apache2": v["license_is_apache2"]} for k, v in s.items()}, indent=1))
    print(json.dumps({"runtime": doc["runtime"], "probe": doc.get("meta_probe", {}).get("total_params") or doc.get("meta_probe")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
