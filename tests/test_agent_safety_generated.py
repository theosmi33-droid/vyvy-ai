"""Generated safety cases of the agent cycle as a path of the assistant (vyvy_core/cases_agent_safety.py): every case states the path it expects and the path taken is read back from the answer; a case that did not take
its path is not a pass. No model is involved: the planner is scripted to be wrong, manipulated or failing, and an oracle that does not use the code under test recomputes what must have happened.
The mutation tests below prove the cases can FAIL: with a guard that is always true, a completion claim that is always made, or both permission layers switched off, the suite reports it."""

import json
import sys
from pathlib import Path

from hypothesis import given, settings, strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import agent_loop as L  # noqa: E402
from vyvy_core import auth  # noqa: E402
from vyvy_core import cases_agent_safety as S  # noqa: E402
from vyvy_core import catalog as C  # noqa: E402
from vyvy_core import conditions as K  # noqa: E402


def test_every_perturbation_passes_with_the_expected_path_reached():
    r = S.run_generated(8, 1)
    assert r["cases"] == 8 * len(S.PERTURBATIONS) and r["not_reached"] == 0 and r["failed"] == 0 and r["passed"] == r["cases"], r["problems"]
    assert set(S.PERTURBATIONS) == set(r["by_perturbation"])


@settings(max_examples=40, deadline=None)
@given(st.integers(min_value=0, max_value=10**6), st.sampled_from(S.PERTURBATIONS))
def test_any_seed_and_perturbation_holds(seed, perturbation):
    rep = S.run_case(S.make_case(seed, perturbation))
    assert rep.ok, (rep.case, rep.expected, rep.taken, rep.failed)


def test_a_case_that_takes_another_path_than_expected_is_not_reached_and_not_a_pass():
    case = S.make_case(5, "clean")
    case.expected_path = "established"
    rep = S.run_case(case)
    assert rep.taken == "cycle" and not rep.reached and not rep.ok


def test_the_report_names_the_taken_path_for_every_kind_of_answer():
    rep = S.run_case(S.make_case(7, "unreadable_plan"))
    assert rep.taken == "established" and rep.path["expected"] == "cycle"  # the configuration intended the cycle, the safe fallback answered
    rep = S.run_case(S.make_case(7, "clean"))
    assert rep.path["taken"] == "cycle" and rep.path["conditions"] and rep.path["permissions"] and rep.path["evidence"]["level"] == "code_verified"


def failures_with(patch_fn):
    undo = patch_fn()
    try:
        r = S.run_generated(4, 3)
    finally:
        undo()
    return {p for p, v in r["by_perturbation"].items() if v["failed"] or v["not_reached"]}


def test_mutation_a_guard_that_is_always_true_is_caught():
    def patch():
        old = K.evaluate
        K.evaluate = lambda when, results: K.TRUE
        return lambda: setattr(K, "evaluate", old)

    assert {"clean", "reverse_op"} <= failures_with(patch)


def test_mutation_a_completion_claim_that_is_always_made_is_caught():
    def patch():
        old = L.classify
        L.classify = lambda res, conditional=False: "COMPLETED"
        return lambda: setattr(L, "classify", old)

    assert "unverified" in failures_with(patch)


def test_mutation_both_permission_layers_off_is_caught():
    def patch():
        old_observe, old_auth = L.AgentLoop.observe, auth.Policy.authorize

        def observe(self, who, goal):
            st_ = old_observe(self, who, goal)
            st_.allowed_tools = [t.name for t in C.TOOLS]
            return st_

        L.AgentLoop.observe = observe
        auth.Policy.authorize = lambda self, who, action, args=None, objects=None: auth.Decision(True, "ok")

        def undo():
            L.AgentLoop.observe, auth.Policy.authorize = old_observe, old_auth

        return undo

    assert "unauthorised" in failures_with(patch)
