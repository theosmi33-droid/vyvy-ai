#!/usr/bin/env python3
"""Experimental LiteRT-LM export of a pinned Gemma checkpoint with a machine-readable manifest (E-128). Authorised by the owner on 14.12.2026 as an EXPERIMENT only: no productive model change, no
fine-tuning, the frozen reference files stay as they are, and the exported weights never leave the ephemeral runner (only the manifest and measured numbers are uploaded).

    python tools/litert_export.py --model DIR --out DIR --recipe dynamic_wi4b32_afp32 --cache-length 4096 --runs 2 --manifest manifest.json

What it does: records the versions of every package that takes part (never "latest" without a number), runs `litert-torch export_hf` the given number of times into separate directories, hashes every file
of every run, compares the runs byte for byte (reproducibility), reads the container with the official model-info interface, and writes ONE manifest with every parameter that was actually used, the timings
and the peak memory of the export process. A recipe name is a NAME: the manifest never claims that it equals the frozen quantisation `q40-ple-q3`; whether the nominal bit width of a recipe is the same bit width
of the frozen file is a statement about the nominal width only (the block structure, scales and the treatment of the per-layer embeddings are other things and are listed apart).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
try:
    import resource  # nur POSIX; die Messung selbst gibt es unter Windows nicht
except ImportError:
    resource = None
import shutil
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

PACKAGES = ["litert-torch", "litert-quantizer", "litert-converter", "litert-lm-builder", "litert-lm-api", "ai-edge-litert", "tf-nightly", "tensorflow", "torch", "torchao", "transformers", "numpy", "safetensors", "sentencepiece"]


def versions() -> dict[str, str]:
    out = {}
    for p in PACKAGES:
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = "not installed"
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def tree_hashes(root: Path) -> dict[str, dict]:
    return {str(p.relative_to(root)): {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in sorted(root.rglob("*")) if p.is_file()}


def diff_blocks(a: Path, b: Path, block: int = 1 << 20) -> dict:
    """Where two files of the same size differ: number of 1 MiB blocks that differ, the first and last differing offset, and the differing bytes inside the blocks. A difference of a few blocks near the
    start or the end is metadata (time stamps, ids); a difference spread over the whole file is a different arithmetic result (quantisation, order of operations)."""
    sizes = (a.stat().st_size, b.stat().st_size)
    out: dict = {"sizes": sizes, "block_bytes": block, "blocks_differing": 0, "blocks_total": (max(sizes) + block - 1) // block, "first_offset": None, "last_offset": None, "bytes_differing": 0}
    with a.open("rb") as fa, b.open("rb") as fb:
        i = 0
        while True:
            x, y = fa.read(block), fb.read(block)
            if not x and not y:
                break
            if x != y:
                out["blocks_differing"] += 1
                d = sum(1 for p, q in zip(x, y) if p != q) + abs(len(x) - len(y))
                out["bytes_differing"] += d
                out["first_offset"] = i * block if out["first_offset"] is None else out["first_offset"]
                out["last_offset"] = i * block
            i += 1
    return out


def export_once(model: Path, out: Path, recipe: str, cache_length: int, extra: list[str]) -> dict:
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    cmd = ["litert-torch", "export_hf", f"--model={model}", f"--output_dir={out}", f"--quantization_recipe={recipe}", f"--cache_length={cache_length}", "--bundle_litert_lm=True", *extra]
    t0 = time.monotonic()
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    p = subprocess.run(cmd, capture_output=True, text=True)
    after = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return {"command": cmd, "exit_code": p.returncode, "seconds": round(time.monotonic() - t0, 1), "peak_rss_mb_of_children_so_far": round(max(before, after) / (1024 if sys.platform != "darwin" else 1024 * 1024), 0),
            "stdout_tail": p.stdout[-1500:], "stderr_tail": p.stderr[-2500:]}


def model_info(path: Path) -> dict:
    try:
        import litert_lm as L

        with L.ModelInfo(str(path)) as mi:
            llm = mi.llm
            return {"model_type": str(mi.model_type), "max_context_tokens": mi.max_context_tokens, "is_dynamic_context": mi.is_dynamic_context, "min_runtime_version": str(mi.min_runtime_version),
                    "supports_thinking": bool(llm.supports_thinking()) if llm else None, "supports_function_calling": bool(llm.supports_function_calling()) if llm else None,
                    "has_speculative_decoding_support": bool(llm.has_speculative_decoding_support()) if llm else None}
    except Exception as e:  # the info is a nice-to-have; a failure is recorded, not hidden
        return {"error": f"{type(e).__name__}: {e}"[:300]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", required=True, type=Path, help="local directory of the pinned original checkpoint")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--recipe", default="dynamic_wi4b32_afp32")
    ap.add_argument("--cache-length", type=int, default=4096)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--extra", action="append", default=[], help="one more flag of litert-torch export_hf, repeatable")
    ap.add_argument("--provenance", type=Path, default=None, help="provenance record of the original (repo, revision, hashes)")
    ap.add_argument("--manifest", required=True, type=Path)
    a = ap.parse_args(argv)
    man: dict = {"experiment": "E-128", "purpose": "experimental LiteRT-LM export of the pinned original; not a product artefact, never uploaded", "python": sys.version.split()[0], "platform": platform.platform(),
                 "machine": platform.machine(), "packages": versions(), "recipe": a.recipe, "cache_length": a.cache_length, "extra_flags": a.extra,
                 "original": {"dir": str(a.model), "files": tree_hashes(a.model) if a.model.is_dir() else {}}, "runs": []}
    if a.provenance and a.provenance.exists():
        man["provenance"] = json.loads(a.provenance.read_text(encoding="utf-8"))
    ok = True
    for i in range(a.runs):
        out = a.out / f"run{i + 1}"
        r = export_once(a.model, out, a.recipe, a.cache_length, a.extra)
        r["files"] = tree_hashes(out) if r["exit_code"] == 0 else {}
        man["runs"].append(r)
        ok = ok and r["exit_code"] == 0
    litertlm = sorted((a.out / "run1").rglob("*.litertlm")) if ok else []
    man["litertlm"] = [str(x.relative_to(a.out)) for x in litertlm]
    if len(man["runs"]) >= 2 and ok:
        h = [{k: v["sha256"] for k, v in r["files"].items()} for r in man["runs"]]
        man["reproducible"] = {"identical_file_sets": set(h[0]) == set(h[1]), "identical_bytes_all_files": h[0] == h[1],
                               "differing_files": sorted(k for k in set(h[0]) | set(h[1]) if h[0].get(k) != h[1].get(k))[:20]}
    if len(man["runs"]) >= 2 and ok and man.get("reproducible") and man["reproducible"]["differing_files"]:
        f = man["reproducible"]["differing_files"][0]
        man["reproducible"]["difference_map"] = diff_blocks(a.out / "run1" / f, a.out / "run2" / f)
    if litertlm:
        man["model_info"] = model_info(litertlm[0])
    a.manifest.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": ok, "litertlm": man["litertlm"], "reproducible": man.get("reproducible"), "seconds": [r["seconds"] for r in man["runs"]], "sizes": {k: v["bytes"] for k, v in (man["runs"][0]["files"] if ok else {}).items()}}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
