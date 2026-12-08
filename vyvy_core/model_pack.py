"""Model packs: the only place where the engine learns what a language model needs (core/model_packs.json).

Router, tools, authorisation, conversation state, RAG, the verification layer and the telemetry know no model. What differs from model to model lives here: the file per hardware class, the runtime and its revision,
the parameters of the chat template (Qwen3.5 switches thinking off with `enable_thinking`; another family has other parameters or none), the server flags per class. A change of the base model is one entry
in the file and a qualification (tools/model_qualify.py, then the office lane), never a change of the engine. Declared parameter counts are the maker's statement, not a Vyvy measurement.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "core" / "model_packs.json"
RUNTIME_REQUIRED = "--slot-save-path slots --reasoning off"  # without it the server answers EVERY slot action, the erase of the prompt cache included, with HTTP 501 (measured on the pinned fork and on upstream, run 48066479455, and read in the server source); the engine's cache isolation (Assistant._bind) needs it. `--reasoning off`: no model thinks before it answers in the product (measured 08.12.2026, round 2: with the template default two candidates spent the whole answer budget on thinking, 12 of 12 and 10 of 12 answers cut; the switch is generic, no per-model template parameter needed). The directory holds nothing unless a client asks for a save: the product starts the server on the loopback address only and never calls save or restore.
STATUS = ("reference", "candidate", "archived", "excluded")


@dataclass(frozen=True)
class ModelPack:
    id: str
    family: str
    status: str
    architecture: str
    total_b: float
    active_b_declared: float
    license: str
    repo: str
    files: dict = field(default_factory=dict)
    runtime: dict = field(default_factory=dict)
    template_kwargs: dict = field(default_factory=dict)
    server_flags: dict = field(default_factory=dict)
    qualification: dict = field(default_factory=dict)
    revision: str = ""  # commit id of the weight repository (immutable); empty = "latest at the time of the run", which is no reference for an acceptance run
    provenance: dict = field(default_factory=dict)  # paths of the provenance records (tools/provenance.py): the files that are used and the unquantised original
    derivation: dict = field(default_factory=dict)  # a vendor-side derivation of the weights (ternary, QAT) with whether it is reproducible by us

    def file_for(self, profile: str) -> str | None:
        return self.files.get(profile)

    def flags_for(self, profile: str) -> str:
        """The flags of the pack for this class plus what the engine needs from EVERY runtime (RUNTIME_REQUIRED)."""
        flags = self.server_flags.get(profile, "")
        for flag in ("--slot-save-path slots", "--reasoning off"):
            if flag.split()[0] not in flags.split():  # whole words: `--reasoning-budget 0` is no `--reasoning off`
                flags = f"{flags} {flag}".strip()
        return flags

    def fits_class(self, profile: str) -> bool:
        """Has an official file for that hardware class (the file size alone does not say it fits: total memory is measured)."""
        return profile in self.files


def load(path: Path = PATH) -> dict[str, ModelPack]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for pid, p in doc["packs"].items():
        out[pid] = ModelPack(pid, p["family"], p["status"], p["architecture"], p["total_b"], p["active_b_declared"], p["license"], p["repo"], p.get("files", {}), p.get("runtime", {}), p.get("template_kwargs", {}),
                             p.get("server_flags", {}), p.get("qualification", {}), p.get("revision", ""), p.get("provenance", {}), p.get("derivation", {}))
    return out


def validate(packs: dict[str, ModelPack]) -> list[str]:
    bad = []
    for pid, p in packs.items():
        if p.status not in STATUS:
            bad.append(f"{pid}: Status {p.status!r}")
        if not p.license or not p.repo or not p.runtime.get("repo"):
            bad.append(f"{pid}: Lizenz, Repository oder Laufzeit fehlt")
        if p.active_b_declared > p.total_b:
            bad.append(f"{pid}: mehr aktive als gesamte Parameter")
    if sum(p.status == "reference" for p in packs.values()) != 1:
        bad.append("genau ein Paket ist die Referenz")
    return bad


_HEX40 = re.compile(r"[0-9a-f]{40}")


def unpinned(packs: dict[str, ModelPack], statuses: tuple[str, ...] = ("reference", "candidate")) -> list[str]:
    """What is not an immutable reference yet: a runtime commit that is no 40-digit hash (HEAD, a branch, a tag) and a weight repository without a revision. An acceptance run needs both; a qualification run
    may start from a moving reference but says so. Excluded and archived packs are not listed."""
    out = []
    for pid, p in packs.items():
        if p.status not in statuses or not p.files:
            continue
        if not _HEX40.fullmatch(p.runtime.get("commit", "")):
            out.append(f"{pid}: Laufzeit {p.runtime.get('repo')}@{p.runtime.get('commit')!r} ist kein unveränderlicher Commit")
        if not _HEX40.fullmatch(p.revision):
            out.append(f"{pid}: Gewichte {p.repo} ohne feste Revision")
    return out


CLASS_LIMIT_MB = {"edge-4gb": 4000, "professional-8gb": 8000}


def class_of(profile: str) -> str:
    """The hardware class of a profile (`edge-4gb-q8_0` -> `edge-4gb`)."""
    for cls in CLASS_LIMIT_MB:
        if profile == cls or profile.startswith(cls + "-"):
            return cls
    raise ValueError(f"Profil {profile!r} gehört zu keiner Klasse")


def capabilities(pack: ModelPack, profile: str) -> dict:
    """The capability profile of a package for the unified model interface: what the engine may rely on. Every field comes from the pack or from the runtime contract that every package must meet (the engine talks
    to an OpenAI-compatible server with JSON-schema constrained output); nothing here names a model family."""
    flags = pack.flags_for(profile).split()
    return {"text_generation": True, "streaming": True, "structured_output": "json_schema", "multi_turn": True, "tool_calls": "engine (route schema), not native", "context_note": "per profile flag -c; limit by memory class",
            "tokenization": "server side (the engine never tokenises)", "vision": any("mmproj" in f for f in (pack.provenance and [pack.provenance.get("files", "")] or [])), "chat_template_kwargs": dict(pack.template_kwargs),
            "thinking_control": "reasoning-budget 0" if "--reasoning-budget" in flags else ("template kwarg" if "enable_thinking" in pack.template_kwargs or "reasoning_effort" in pack.template_kwargs else "server flag --reasoning off"),
            "speculative": [f.split("=")[0] for f in flags if f in ("draft-mtp", "draft-dflash")], "memory_limit_mb": CLASS_LIMIT_MB[class_of(profile)], "runtime": dict(pack.runtime), "server_flags": " ".join(flags)}
