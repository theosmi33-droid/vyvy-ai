"""Choice between already qualified processing paths: the simplest path that is sufficient and qualified, never an escalation to a larger model, never a second large model held in memory, never a cloud call.

The choice is a pure function of facts the code reads before any answer exists (the words of the request, the machine, what is qualified). It returns the path AND the reasons, so that a decision can be read back
in the trace and tested. Paths:
  purpose_guard  the purpose limit declines (ai_act); always first, never overridden
  established    the established path of the assistant (route, tool, check, write); the reference and the fallback
  cycle          the agent cycle (agent_loop.py) for a request with a condition; only when the cycle is qualified for this machine class and the flag is on

`QUALIFIED` is data, not a claim: the cycle stays False here until the release gates (safety S08 to S10 with the cycle as path, an independent acceptance, a measured memory and latency on the target hardware) are passed
and the owner sets it. Nothing in this module loads or starts a model.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .agent_loop import CONDITION

QUALIFIED = {"established": True, "cycle": False}  # the cycle is measured (E-100) but not qualified for the product
MIN_RAM_MB = {"cycle": 4096}  # the cycle holds no second model; its need is that of the established path plus a state of a few kilobytes (measured peak of the benchmark process: 3.6 GB with E2B)


@dataclass
class Decision:
    path: str
    reasons: list[str] = field(default_factory=list)
    rejected: dict = field(default_factory=dict)


def choose(utterance: str, *, purpose_blocked: bool = False, ram_mb: int = 0, cycle_flag: bool = False, qualified: dict | None = None, loaded_models: int = 1) -> Decision:
    q = {**QUALIFIED, **(qualified or {})}
    if purpose_blocked:
        return Decision("purpose_guard", ["the purpose limit comes first"])
    d = Decision("established", ["simplest sufficient path"])
    if not CONDITION.search(utterance):
        d.rejected["cycle"] = "the request has no condition"
        return d
    if not cycle_flag:
        d.rejected["cycle"] = "flag off (default)"
    elif not q["cycle"]:
        d.rejected["cycle"] = "not qualified"
    elif ram_mb and ram_mb < MIN_RAM_MB["cycle"]:
        d.rejected["cycle"] = f"memory below {MIN_RAM_MB['cycle']} MB"
    elif loaded_models > 1:
        d.rejected["cycle"] = "a second large model is not held in memory"
    else:
        return Decision("cycle", ["the request has a condition", "the cycle is qualified for this machine"], {"established": "needs the cycle for the condition"})
    return d
