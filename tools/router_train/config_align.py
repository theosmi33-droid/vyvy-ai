#!/usr/bin/env python3
"""After the fine-tuning the saved `config.json` of a model may differ from the base model's in keys that describe the ARCHITECTURE (names changed between Transformers versions, defaults written out or dropped). The
GGUF converter of llama.cpp reads those keys: a checkpoint with a lost or renamed layer description is exported with the wrong layer kinds and the file does not load
(cloud preflight 48791124240: `tensor 'blk.0.ssm_in.weight' not found` for a model whose layers are all attention). Training changes weights, never the architecture, so the architecture keys of the BASE config are
authoritative: this tool lists every difference and copies the base value for each key that is not a harmless bookkeeping key.

    python tools/router_train/config_align.py --base base/config.json --saved out/router/config.json [--apply]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BOOKKEEPING = {"dtype", "torch_dtype", "transformers_version", "use_cache", "_name_or_path", "pad_token_id", "eos_token_id", "bos_token_id", "generation_config", "architectures_note", "quantization_config", "output_attentions", "output_hidden_states"}


def diff(base: dict, saved: dict) -> dict[str, dict]:
    """Per differing key: {"base": ..., "saved": ...}; a key only on one side shows `<missing>` on the other."""
    out: dict[str, dict] = {}
    for k in sorted(set(base) | set(saved)):
        b, s = base.get(k, "<missing>"), saved.get(k, "<missing>")
        if b != s:
            out[k] = {"base": b, "saved": s}
    return out


def align(base: dict, saved: dict) -> tuple[dict, list[str]]:
    """The saved config with every non-bookkeeping difference replaced by the base value (and keys that exist only in the base added); returns it with the list of keys that were changed."""
    merged, changed = dict(saved), []
    for k, d in diff(base, saved).items():
        if k in BOOKKEEPING:
            continue
        if d["base"] == "<missing>":
            continue  # a key the base config does not know stays as saved
        merged[k] = d["base"]
        changed.append(k)
    return merged, changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--saved", type=Path, required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    base, saved = json.loads(a.base.read_text(encoding="utf-8")), json.loads(a.saved.read_text(encoding="utf-8"))
    d = diff(base, saved)
    print(json.dumps({"differences": {k: {"base": str(v["base"])[:80], "saved": str(v["saved"])[:80]} for k, v in d.items()}}, ensure_ascii=False))
    if a.apply:
        merged, changed = align(base, saved)
        a.saved.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"aligned_keys": changed}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
