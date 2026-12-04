"""Vyvy Model Specification 1: what a Vyvy model artifact is, written down so it can be checked without loading it.

A MicroMoE artifact is the router and expert weights only (research/moe/micromoe.py `save`); the frozen base is a pinned public model
named by repository and commit. The specification records:

  architecture   name and format version, expert kind (full | delta), experts, top-k, delta rank, layers that carry experts
  base           repository, commit, licence, tokenizer repository and commit, the dimensions the experts are built against
  tensors        every tensor of the artifact: name, dtype, shape (read from the safetensors header, never by loading the data)
  quantisation   null until a quantised artifact exists
  files          sha256 and size of every file of the artifact
  licence        of the artifact and of the base
  version        of the model

Loading rules (what `verify` enforces): weights only in safetensors, never pickle (no .pt, .pth, .bin, .pkl, .ckpt in the directory),
tensor names, dtypes and shapes exactly as the specification lists them and as the configuration implies, file checksums equal, a licence
named for both the artifact and the base. Nothing here executes artifact content.

    python -m vsae.model.spec build  --dir DIR --base-config config.json --base-repo R --base-revision SHA --base-license L --license L --version V
    python -m vsae.model.spec verify --dir DIR
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

SPEC_FORMAT = "vyvy-model-spec"
SPEC_VERSION = 1
SPEC_FILE = "vyvy_model_spec.json"
WEIGHTS_FILE = "micromoe.safetensors"
CONFIG_FILE = "micromoe_config.json"
FORBIDDEN_SUFFIXES = (".pt", ".pth", ".bin", ".pkl", ".pickle", ".ckpt")
KINDS = ("full", "delta")


class SpecError(ValueError):
    """The artifact or the specification breaks a rule; the message names the rule."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_safetensors_header(path: Path) -> dict[str, dict]:
    """Name -> {dtype, shape} from the file header. The tensor data is not read."""
    size = path.stat().st_size
    with path.open("rb") as fh:
        raw = fh.read(8)
        if len(raw) != 8:
            raise SpecError(f"{path.name} is not a safetensors file (too short)")
        (n,) = struct.unpack("<Q", raw)
        if n == 0 or n > min(size - 8, 100 * 1024 * 1024):
            raise SpecError(f"{path.name} has an implausible safetensors header length {n}")
        try:
            header = json.loads(fh.read(n))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SpecError(f"{path.name} has an unreadable safetensors header") from exc
    out = {}
    for name, meta in header.items():
        if name == "__metadata__":
            continue
        if not isinstance(meta, dict) or "dtype" not in meta or "shape" not in meta:
            raise SpecError(f"tensor {name} has no dtype or shape in the header")
        out[name] = {"dtype": meta["dtype"], "shape": list(meta["shape"])}
    return out


def expected_tensors(cfg: dict, hidden: int, inter: int) -> dict[str, tuple[str, list[int]]]:
    """Tensor names and shapes the MicroMoE configuration implies (dtype F32: router, experts and deltas are kept in float32)."""
    out: dict[str, tuple[str, list[int]]] = {}
    experts, rank = cfg["experts"], cfg["rank"]
    for layer in cfg["layers"]:
        base = f"model.layers.{layer}.mlp"
        out[f"{base}.router.weight"] = ("F32", [experts, hidden])
        if cfg["kind"] == "delta":
            out[f"{base}.a"] = ("F32", [experts, inter, rank])
            out[f"{base}.b"] = ("F32", [experts, rank, hidden])
        else:
            for e in range(experts):
                out[f"{base}.moe_experts.{e}.gate_proj.weight"] = ("F32", [inter, hidden])
                out[f"{base}.moe_experts.{e}.up_proj.weight"] = ("F32", [inter, hidden])
                out[f"{base}.moe_experts.{e}.down_proj.weight"] = ("F32", [hidden, inter])
    return out


def canonical(spec: dict) -> bytes:
    body = {k: v for k, v in spec.items() if k != "spec_sha256"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def check_directory(directory: Path) -> None:
    for item in directory.rglob("*"):
        if item.is_file() and item.suffix.lower() in FORBIDDEN_SUFFIXES:
            raise SpecError(f"{item.name}: serialised Python objects are not accepted, weights are safetensors only")


def build(directory: Path, *, base_config: dict, base_repo: str, base_revision: str, base_license: str, license_id: str, version: str,
          tokenizer_repo: str | None = None, tokenizer_revision: str | None = None, name: str = "vyvy-micromoe") -> dict:
    """The specification of the artifact in `directory` (micromoe.safetensors and micromoe_config.json written by micromoe.save)."""
    check_directory(directory)
    cfg = json.loads((directory / CONFIG_FILE).read_text(encoding="utf-8"))
    for field, value in (("base repository", base_repo), ("base revision", base_revision), ("base licence", base_license), ("licence", license_id),
                         ("model version", version)):
        if not value:
            raise SpecError(f"{field} is required")
    if len(base_revision) != 40 or set(base_revision) - set("0123456789abcdef"):
        raise SpecError("the base revision must be a full commit hash, not a branch or tag")
    hidden, inter = int(base_config["hidden_size"]), int(base_config["intermediate_size"])
    tensors = read_safetensors_header(directory / WEIGHTS_FILE)
    spec = {
        "format": SPEC_FORMAT, "spec_version": SPEC_VERSION, "name": name, "model_version": version, "license": license_id,
        "architecture": {"family": "vyvy-micromoe", "format": cfg.get("format"), "expert_kind": cfg["kind"], "experts": cfg["experts"], "top_k": cfg["topk"],
                         "delta_rank": cfg["rank"] if cfg["kind"] == "delta" else None, "moe_layers": cfg["layers"], "total_layers": cfg["total_layers"],
                         "router": {"type": "linear", "bias": False, "dtype": "F32", "gate": "softmax over experts, top-k, renormalised to sum 1"},
                         "shared_mlp": cfg["kind"] == "delta"},
        "base": {"repository": base_repo, "revision": base_revision, "license": base_license, "model_type": base_config.get("model_type"),
                 "hidden_size": hidden, "intermediate_size": inter, "num_hidden_layers": base_config.get("num_hidden_layers"),
                 "attention": {"num_attention_heads": base_config.get("num_attention_heads"), "num_key_value_heads": base_config.get("num_key_value_heads")},
                 "vocab_size": base_config.get("vocab_size"), "max_position_embeddings": base_config.get("max_position_embeddings"),
                 "context_length": base_config.get("max_position_embeddings")},
        "tokenizer": {"repository": tokenizer_repo or base_repo, "revision": tokenizer_revision or base_revision},
        "tensors": {n: tensors[n] for n in sorted(tensors)},
        "quantization": None,
        "files": {f: {"sha256": sha256_file(directory / f), "bytes": (directory / f).stat().st_size} for f in (WEIGHTS_FILE, CONFIG_FILE)},
    }
    spec["spec_sha256"] = hashlib.sha256(canonical(spec)).hexdigest()
    return spec


def verify(directory: Path) -> dict:
    """Check the artifact against its specification; raises SpecError naming the first broken rule, returns a short report otherwise."""
    check_directory(directory)
    spec_path = directory / SPEC_FILE
    if not spec_path.exists():
        raise SpecError(f"{SPEC_FILE} is missing")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if spec.get("format") != SPEC_FORMAT or spec.get("spec_version") != SPEC_VERSION:
        raise SpecError(f"unknown specification format {spec.get('format')} {spec.get('spec_version')}")
    if hashlib.sha256(canonical(spec)).hexdigest() != spec.get("spec_sha256"):
        raise SpecError("the specification was changed after it was written (spec_sha256 differs)")
    for field in ("license",):
        if not spec.get(field) or not spec.get("base", {}).get("license"):
            raise SpecError("a licence is required for the artifact and for the base")
    for f, meta in spec["files"].items():
        path = directory / f
        if not path.exists():
            raise SpecError(f"{f} is missing")
        if path.stat().st_size != meta["bytes"] or sha256_file(path) != meta["sha256"]:
            raise SpecError(f"{f} does not match its checksum")
    actual = read_safetensors_header(directory / WEIGHTS_FILE)
    if actual != spec["tensors"]:
        missing = sorted(set(spec["tensors"]) - set(actual))[:3]
        extra = sorted(set(actual) - set(spec["tensors"]))[:3]
        raise SpecError(f"the tensors differ from the specification (missing {missing}, unexpected {extra}, or a dtype or shape differs)")
    cfg = json.loads((directory / CONFIG_FILE).read_text(encoding="utf-8"))
    arch = spec["architecture"]
    for key, spec_key in (("kind", "expert_kind"), ("experts", "experts"), ("topk", "top_k"), ("layers", "moe_layers")):
        if cfg[key] != arch[spec_key]:
            raise SpecError(f"the configuration says {key}={cfg[key]}, the specification {arch[spec_key]}")
    if arch["expert_kind"] not in KINDS or not 1 <= arch["top_k"] <= arch["experts"]:
        raise SpecError("expert kind or top-k is outside what the format allows")
    want = expected_tensors(cfg, spec["base"]["hidden_size"], spec["base"]["intermediate_size"])
    shapes = {n: (m["dtype"], m["shape"]) for n, m in actual.items()}
    if shapes != want:
        raise SpecError("the tensors are not the ones this configuration and these base dimensions imply")
    return {"ok": True, "tensors": len(actual), "bytes": spec["files"][WEIGHTS_FILE]["bytes"], "expert_kind": arch["expert_kind"],
            "experts": arch["experts"], "top_k": arch["top_k"], "base": f"{spec['base']['repository']}@{spec['base']['revision'][:8]}"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--dir", type=Path, required=True)
    b.add_argument("--base-config", type=Path, required=True, help="the base model's config.json")
    b.add_argument("--base-repo", required=True)
    b.add_argument("--base-revision", required=True)
    b.add_argument("--base-license", required=True)
    b.add_argument("--license", dest="license_id", required=True)
    b.add_argument("--version", required=True)
    b.add_argument("--name", default="vyvy-micromoe")
    v = sub.add_parser("verify")
    v.add_argument("--dir", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        if a.cmd == "build":
            spec = build(a.dir, base_config=json.loads(a.base_config.read_text(encoding="utf-8")), base_repo=a.base_repo, base_revision=a.base_revision,
                         base_license=a.base_license, license_id=a.license_id, version=a.version, name=a.name)
            (a.dir / SPEC_FILE).write_text(json.dumps(spec, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            print(json.dumps({"written": str(a.dir / SPEC_FILE), "spec_sha256": spec["spec_sha256"]}))
        else:
            print(json.dumps(verify(a.dir)))
    except (SpecError, OSError, KeyError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
