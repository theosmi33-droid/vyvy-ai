#!/usr/bin/env python3
"""Fetch only the files that match allow-patterns from a pinned Hugging Face revision, after tools/hf_preflight.py has approved the plan (size, disk, budget).

    python tools/hf_fetch_pinned.py --repo Qwen/Qwen4-35B-A3B --revision <40 hex> --pattern config.json --pattern 'tokenizer-compat/*' --out DIR --max-bytes 50000000
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import hf_preflight


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--pattern", action="append", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-bytes", type=int, required=True)
    p.add_argument("--verify-sha", action="store_true", help="compare the SHA-256 of every LFS file with the one the Hugging Face API publishes")
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(f"https://huggingface.co/api/models/{a.repo}/revision/{a.revision}?blobs=true", timeout=60) as r:
        info = json.loads(r.read())
    plan = hf_preflight.plan_download(info["siblings"], a.pattern, revision=a.revision, free_disk=shutil.disk_usage(a.out).free, byte_budget=a.max_bytes)
    print(json.dumps({k: plan[k] for k in ("ok", "why", "bytes", "files")}))
    if not plan["ok"]:
        return 2
    lfs = {x["rfilename"]: (x.get("lfs") or {}).get("sha256") for x in info["siblings"]}

    def one(f: str) -> str | None:
        dest = a.out / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f"https://huggingface.co/{a.repo}/resolve/{a.revision}/{f}", timeout=120) as r, dest.open("wb") as o:
            shutil.copyfileobj(r, o, 1 << 24)
        if a.verify_sha and lfs.get(f):
            h = hashlib.sha256()
            with dest.open("rb") as fh:
                while chunk := fh.read(1 << 24):
                    h.update(chunk)
            if h.hexdigest() != lfs[f]:
                return f
        return None

    with ThreadPoolExecutor(a.workers) as ex:
        bad = [f for f in ex.map(one, plan["files"]) if f]
    if bad:
        print(json.dumps({"sha_mismatch": bad}))
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
