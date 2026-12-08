#!/usr/bin/env python3
"""Vyvy quantisation recipes (core/quant_recipes.json): validated, turned into the command line of llama-quantize, and the best recipe chosen within a memory budget from measured results.

    python tools/quant_recipe.py list
    python tools/quant_recipe.py argv <recipe> --in model-bf16.gguf --out out.gguf [--imatrix imatrix.gguf] [--dry-run]      prints one shell-safe line (arguments only, the binary comes from the caller)
    python tools/quant_recipe.py select --results <dir with gate-<name>.json and size-<name>.json> --budget-mb 3000 [--prefix <slug>-]

Rules (the owner decision of 09.12.2026): quantisation only from high-precision original or own training weights, never again from an already strongly quantised file as a production procedure (the pipeline starts from
BF16/F16 and refuses a model file that is not one); every recipe is a hypothesis that is measured against the control recipe; selection takes the lowest mean KLD that passes the gate AND fits the budget.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "core" / "quant_recipes.json"
ALLOWED_FLAGS = {"--output-tensor-type", "--token-embedding-type", "--tensor-type", "--target-size", "--target-bpw", "--leave-output-tensor", "--pure"}
TENSOR_TYPE = re.compile(r"^[A-Za-z0-9_.*|()\[\]-]+=(?:q[2-8]_[0-9a-z_]+|iq[0-9]_[a-z]+|f16|bf16|f32)$", re.I)
SIZE = re.compile(r"^[0-9]+(?:\.[0-9]+)?(?:b|kib|mib|gib|k|m|g)?$", re.I)
GGML = re.compile(r"^(?:q[2-8]_[0-9a-z_]+|iq[0-9]_[a-z]+|f16|bf16|f32)$", re.I)
HIGH_PRECISION_SOURCES = ("bf16", "f16", "f32")


def load(path: Path = PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(doc: dict) -> list[str]:
    bad = []
    for rid, r in doc["recipes"].items():
        if r["type"] not in doc["types"]:
            bad.append(f"{rid}: Typ {r['type']} nicht erlaubt")
        if not r.get("hypothesis"):
            bad.append(f"{rid}: ohne Hypothese")
        args, i = r.get("args", []), 0
        while i < len(args):
            flag = args[i]
            if flag not in ALLOWED_FLAGS:
                bad.append(f"{rid}: Option {flag} nicht erlaubt")
                break
            takes = flag not in ("--leave-output-tensor", "--pure")
            val = args[i + 1] if takes and i + 1 < len(args) else None
            if takes and val is None:
                bad.append(f"{rid}: {flag} ohne Wert")
                break
            if flag == "--tensor-type" and not TENSOR_TYPE.match(val):
                bad.append(f"{rid}: --tensor-type {val!r} ungültig")
            if flag in ("--output-tensor-type", "--token-embedding-type") and not GGML.match(val):
                bad.append(f"{rid}: {flag} {val!r} ungültig")
            if flag == "--target-size" and not SIZE.match(val):
                bad.append(f"{rid}: --target-size {val!r} ungültig")
            if flag == "--target-bpw" and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", val):
                bad.append(f"{rid}: --target-bpw {val!r} ungültig")
            i += 2 if takes else 1
        if ("--target-size" in args) and ("--target-bpw" in args):
            bad.append(f"{rid}: --target-size und --target-bpw schließen sich aus")
    return bad


def argv(doc: dict, recipe: str, src: str, dst: str, imatrix: str | None = None, dry_run: bool = False, source_precision: str = "bf16") -> list[str]:
    """Arguments of llama-quantize for one recipe. The source must be high precision (see HIGH_PRECISION_SOURCES): a quantised source is refused."""
    if source_precision.lower() not in HIGH_PRECISION_SOURCES:
        raise ValueError(f"Quelle {source_precision!r} ist nicht hochpräzise: keine erneute Quantisierung stark quantisierter Gewichte als Produktionsverfahren")
    r = doc["recipes"][recipe]
    out = list(r["args"])
    if r["imatrix"]:
        if not imatrix:
            raise ValueError(f"{recipe}: braucht eine Wichtungsmatrix")
        out = ["--imatrix", imatrix, *out]
    if dry_run:
        out = ["--dry-run", *out]
    return [*out, src] + ([] if dry_run else [dst]) + [r["type"]]


def select(results: Path, budget_mb: float, prefix: str = "") -> dict:
    """Among the measured variants the one with the lowest mean KLD that passed the gate (safe, then usable) and fits the budget in file size; the table lists every variant with its reason."""
    rows = []
    for g in sorted(results.glob(f"gate-{prefix}*.json")):
        name = g.stem[len("gate-"):]
        gate = json.loads(g.read_text(encoding="utf-8"))
        sz = results / f"size-{name}.json"
        size = json.loads(sz.read_text(encoding="utf-8")).get("bytes") if sz.exists() else None
        kld = (gate.get("values") or {}).get("mean_kld")
        reason = "ok"
        if gate.get("verdict") not in ("safe", "usable"):
            reason = f"Tor: {gate.get('verdict')}"
        elif size is None:
            reason = "Größe unbekannt"
        elif size / 1e6 > budget_mb:
            reason = f"über dem Budget ({round(size / 1e6)} MB)"
        rows.append({"name": name, "verdict": gate.get("verdict"), "mean_kld": kld, "size_mb": round(size / 1e6) if size else None, "eligible": reason == "ok", "reason": reason})
    eligible = [r for r in rows if r["eligible"] and r["mean_kld"] is not None]
    best = min(eligible, key=lambda r: (r["verdict"] != "safe", r["mean_kld"])) if eligible else None
    return {"budget_mb": budget_mb, "best": best, "table": sorted(rows, key=lambda r: (r["mean_kld"] is None, r["mean_kld"] or 0))}


def main(argv_: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    a_ = sub.add_parser("argv")
    a_.add_argument("recipe")
    a_.add_argument("--in", dest="src", required=True)
    a_.add_argument("--out", dest="dst", default="")
    a_.add_argument("--imatrix")
    a_.add_argument("--dry-run", action="store_true")
    a_.add_argument("--source-precision", default="bf16")
    s = sub.add_parser("select")
    s.add_argument("--results", type=Path, required=True)
    s.add_argument("--budget-mb", type=float, required=True)
    s.add_argument("--prefix", default="")
    a = p.parse_args(argv_)
    doc = load()
    bad = validate(doc)
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 2
    if a.cmd == "list":
        for rid, r in doc["recipes"].items():
            print(f"{rid}: {r['type']} {' '.join(r['args'])} | {r['hypothesis']}")
        return 0
    if a.cmd == "argv":
        print(shlex.join(argv(doc, a.recipe, a.src, a.dst, a.imatrix, a.dry_run, a.source_precision)))
        return 0
    print(json.dumps(select(a.results, a.budget_mb, a.prefix), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
