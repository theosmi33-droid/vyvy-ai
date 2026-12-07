"""Replaceable inference backends and the rule which of them may be offered on a machine.

Every backend speaks one interface (an OpenAI-compatible chat endpoint, see llm.py), so the engine does not depend on a vendor. A backend is OFFERED only when its requirements are
known to be met: an unknown GPU is not assumed, an experimental backend is never selected automatically, and a backend that has not passed the same acceptance (ten office tasks and the
speed protocol on the SAME package) is not released. Quality of one backend is never combined with the speed of another.
"""

from __future__ import annotations

from dataclasses import dataclass

from .hardware import GB, Host, Profile


@dataclass(frozen=True)
class BackendSpec:
    name: str
    engine: str
    licence: str
    source: str
    pinned: str  # commit the engine is built from (source build in CI, never a downloaded binary)
    needs_gpu_or_apple_silicon: bool
    min_ai_budget_bytes: int
    status: str  # default | experimental
    api: str = "openai-compatible"
    note: str = ""


BACKENDS: dict[str, BackendSpec] = {b.name: b for b in [
    BackendSpec("llama.cpp", "llama.cpp server (PrismML fork, MIT, built from source)", "MIT", "https://github.com/PrismML-Eng/llama.cpp", "ba8becbe83fc7026ead9775f9f9696b576f64417",
                False, 0, "default", note="CPU path of the product; the measured reference of every result so far"),
    BackendSpec("strata", "Strata engine and server (MIT, built from source)", "MIT", "https://github.com/niko1221/strata", "209be8e612f987e3f1ccb76f74e2dd16368106eb",
                True, 8 * GB, "experimental", note="large-MoE engine for graphics cards and Apple silicon; its model catalogue does not list the Qwen3.5-4B base; not offered on the Edge class; "
                "evaluation first (docs/strata-evaluation.md)"),
]}


def offered(host: Host, profile: Profile, backends: dict[str, BackendSpec] = BACKENDS) -> dict[str, dict]:
    """For every backend: whether it may be offered on this host and profile, and why not. Never raises, never guesses."""
    out: dict[str, dict] = {}
    apple = "darwin" in host.os.lower() and any(x in (host.cpu_model or "").lower() for x in ("apple", "m1", "m2", "m3", "m4", "m5"))
    for name, b in backends.items():
        why = []
        if b.needs_gpu_or_apple_silicon and not (apple or host.gpu):
            why.append("no supported GPU or Apple silicon known on this host")
        if profile.ai_budget_bytes < b.min_ai_budget_bytes:
            why.append(f"profile {profile.key} is below the {b.min_ai_budget_bytes / GB:.0f} GB the backend is meant for")
        if b.status != "default":
            why.append("experimental: only by explicit configuration after its own acceptance, never selected automatically")
        out[name] = {"offered": not why, "reasons": why, "status": b.status, "pinned": b.pinned, "licence": b.licence}
    return out


def automatic_choice(host: Host, profile: Profile) -> str:
    """The backend used without any configuration: the default one, always."""
    return next(n for n, b in BACKENDS.items() if b.status == "default")
