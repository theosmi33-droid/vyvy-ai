#!/usr/bin/env python3
"""EXP-105: how many tokens a German command costs in each model family's tokenizer.

    python tools/research_tokenizers.py --out out/ --exp EXP-105 --label tokenizers --run 123

Only tokenizer files are fetched (public, a few MB); no model weights. Only models whose licence is
verified_commercial_ok in research/catalog/models.json are measured. Text: the development set of
contract 2 (German office commands, 245 sentences). A tokenizer that cannot be loaded is a result
too (error recorded), never skipped silently. Writes one result file per model, numbers only.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ("tokenizer.json", "tokenizer_config.json", "tokenizer.model", "vocab.json", "merges.txt", "tekken.json", "special_tokens_map.json")


def count_all(tok, texts: list[str]) -> list[int]:
    return [len(tok.encode(t).ids) for t in texts]


def measure(hf_id: str, texts: list[str], workdir: Path) -> dict:
    from huggingface_hub import hf_hub_download
    from huggingface_hub.utils import EntryNotFoundError
    from tokenizers import Tokenizer

    got = {}
    for name in FILES:
        try:
            got[name] = hf_hub_download(hf_id, name, local_dir=workdir / hf_id.replace("/", "_"))
        except EntryNotFoundError:
            continue
    if "tokenizer.json" not in got:
        return {"error": f"no tokenizer.json in {hf_id} (files fetched: {sorted(got)})"}
    tok = Tokenizer.from_file(got["tokenizer.json"])
    n = count_all(tok, texts)
    chars = [len(t) for t in texts]
    return {"vocab_size": tok.get_vocab_size(), "sentences": len(texts), "tokens_total": sum(n), "chars_total": sum(chars),
            "tokens_per_char": round(sum(n) / sum(chars), 4), "chars_per_token": round(sum(chars) / sum(n), 3),
            "tokens_per_sentence_median": statistics.median(n), "tokens_per_sentence_max": max(n)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--exp", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--data", type=Path, default=ROOT / "data" / "holdout_dev_c2.json")
    args = p.parse_args(argv)
    texts = [i["text"] for i in json.loads(args.data.read_text(encoding="utf-8"))["items"]]
    models = json.loads((ROOT / "research" / "catalog" / "models.json").read_text(encoding="utf-8"))["models"]
    args.out.mkdir(parents=True, exist_ok=True)
    work = args.out / "_tok"
    failed = 0
    for m in models:
        if not m.get("hf_id") or m["licence"]["status"] != "verified_commercial_ok":
            continue
        try:
            res = measure(m["hf_id"], texts, work)
        except Exception as exc:  # noqa: BLE001  (any load error is the result of this tokenizer)
            res = {"error": f"{type(exc).__name__}: {exc}"[:300]}
        failed += "error" in res
        label = f"{args.label}-{m['id']}"
        doc = {"experiment": args.exp, "label": label, "kind": "tokenizer efficiency on the contract 2 development set (CPU, no model weights)",
               "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "workflow_run": args.run, "model_id": m["id"],
               "hf_id": m["hf_id"], "decision": None, "speed": None, "tokenizer": res}
        (args.out / f"{args.exp}_{label}_{args.run}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        print(f"{label}: {res}")
    return 0 if failed < len(models) else 1


if __name__ == "__main__":
    sys.exit(main())
