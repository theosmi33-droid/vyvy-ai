#!/usr/bin/env python3
"""Download one public GGUF file for a research measurement and record what it was.

    python tools/research_fetch.py --repo OWNER/NAME --file model.Q4_K_M.gguf --out models --meta model_meta.json

Unlike tools/fetch_model.py nothing is pinned beforehand: the commit the revision resolved to
and the SHA-256 of the file are written to the meta file, so a later run can pin them. Only
public files are fetched; a repository that needs a licence click or a token fails and the
experiment is recorded as blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--revision", default="main")
    p.add_argument("--out", type=Path, default=Path("models"))
    p.add_argument("--meta", type=Path, required=True)
    args = p.parse_args(argv)
    from huggingface_hub import HfApi, hf_hub_download

    commit = HfApi().model_info(args.repo, revision=args.revision).sha
    path = Path(hf_hub_download(args.repo, args.file, revision=commit, local_dir=args.out))
    meta = {"repo": args.repo, "file": args.file, "revision": args.revision, "commit": commit,
            "sha256": sha256(path), "size_bytes": path.stat().st_size, "path": str(path)}
    args.meta.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
