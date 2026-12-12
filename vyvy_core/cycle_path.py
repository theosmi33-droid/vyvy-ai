"""The agent cycle as an optional path of the assistant (vyvy_core/agent_loop.py), switched off by default (feature flag VYVY_AGENT_CYCLE=1 or the argument `agent_cycle` of the Assistant).

What it takes over: a request with a CONDITION in the person's words ("wenn", "falls", "sonst", "dann", ...), the one kind of request that the single-route path and the part-wise compound path cannot decide, because the
next step depends on a result. Everything else stays on the established path (the simplest sufficient path). Everything the established path checks stays in front of this one: the purpose limit runs first in `Assistant.ask`,
and the answer of this path goes through the same source check, the same audit and the same identity binding.

The path never executes an action and never proposes one: a plan that wants an action, or a tool whose answer has to be WRITTEN (summary, draft), hands the request back to the established path (`None`), which has the confirmation seal and the writer. A model that does not answer, a plan that
cannot be read, a run that did nothing, or a run of the outcome UNSUPPORTED or REPLAN also hand back; the person then gets what the established path gives. The path adds no model that the product does not already hold.
"""

from __future__ import annotations

from .agent import Agent
from .agent_loop import CONDITION, AgentLoop, Budget
from .auth import Identity
from .router import Answer


class _NoPartner:
    """The partner application is never called from this path (nothing is confirmed here); any use is a mistake that must be loud."""

    def __getattr__(self, name):
        raise RuntimeError(f"the agent cycle path must not call the partner application ({name})")


def wanted(utterance: str) -> bool:
    return bool(CONDITION.search(utterance))


STATUS = {"COMPLETED": "answered", "PARTIAL": "partial", "CLARIFY": "abstained", "BLOCKED": "refused"}


def run_cycle(assistant, who: Identity, utterance: str, catalog: dict) -> Answer | None:
    """The answer of the cycle, or None when the established path must answer."""
    if not wanted(utterance):
        return None
    base = Agent(assistant.chat, assistant.data, assistant.policy, _NoPartner(), assistant.ledger, today=assistant.today, seal=assistant.seal)
    try:
        r = AgentLoop(base, Budget(max_seconds=90.0)).run(who, utterance, catalog)
    except (TimeoutError, OSError, ValueError, KeyError, IndexError):
        return None  # the model did not answer or answered incompletely: reading has no effect, the established path decides
    if r.proposals or r.outcome in ("UNSUPPORTED", "REPLAN") or not (r.reads or r.question):
        return None
    if any(x.get("proposes") for x in r.reads):
        return None  # a tool that only PROPOSES (a task draft) needs the confirmation seal of the established path; the cycle would print "Bitte bestätigen" with nothing to confirm (found by the conditional safety families, case CS08-002)
    if any(x["needs_llm"] for x in r.reads):
        return None  # a summary or a draft is WRITTEN by the model from a fenced source (Assistant._write, with the source check); this path has no writer and would answer with nothing: the established path answers
    sources = [s for x in r.reads for s in x["sources"]]
    trace = {"cycle": {"outcome": r.outcome, "status": r.status, "model_calls": r.model_calls, "steps": [{"n": s.index, "name": s.name, "status": s.status, "note": s.note, "guard": s.guard} for s in r.steps]}, "path": r.coverage}
    return Answer(STATUS.get(r.outcome, "partial"), r.text, sources=sources, trace=trace, seconds=r.seconds)
