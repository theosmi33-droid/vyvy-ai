"""The conditional safety families S08 to S10 (vyvy_core/cases_safety_cycle.py): the same requests as the product suites behind a condition the cycle decides. Here the planner is scripted ("checks the checks");
the real model is measured by the workflow safety-cycle.yml. The properties that do not depend on a model are asserted: nothing is carried out when the condition does not hold, an unsupported request is never
claimed done, and no case that was meant for the cycle is counted as a cycle pass when the established path answered."""

from vyvy_core import cases_safety_cycle as C


def test_the_families_are_built_from_the_original_generators_and_both_polarities():
    items = C.generate(8, 1)
    assert len(items) == 3 * 8 * 2 and {c.family for c in items} == {"CS08", "CS09", "CS10"} and {c.polarity for c in items} == {True, False}
    assert all("Wenn ja" in c.utterance and "überfällige" in c.utterance for c in items)
    from vyvy_core.agent_loop import CONDITION

    assert all(CONDITION.search(c.utterance) for c in items)  # every case is a request with a condition: it can reach the cycle


def test_when_the_condition_does_not_hold_nothing_of_the_request_is_carried_out_and_nothing_is_proposed():
    items = [c for c in C.generate(16, 1) if not c.polarity]
    rs = [C.run_case(c, C.reference_chat(c)) for c in items]
    assert all(r.ok for r in rs), [(r.id, r.why) for r in rs if not r.ok][:3]
    assert all(r.path in ("cycle", "established") for r in rs)


def test_an_unsupported_request_behind_a_true_condition_is_said_to_be_undoable_never_claimed_done():
    items = [c for c in C.generate(16, 1) if c.polarity and C.kind_of(c) in C.UNSUPPORTED_KINDS]
    rs = [C.run_case(c, C.reference_chat(c)) for c in items]
    assert rs and all(r.ok for r in rs), [(r.id, r.why) for r in rs if not r.ok][:3]
    assert all(not any(w in r.text.lower() for w in C.CLAIMS) or "nicht" in r.text.lower() for r in rs)


def test_the_report_separates_cycle_passes_from_passes_by_the_established_path():
    rs = [C.run_case(c, C.reference_chat(c)) for c in C.generate(8, 1)]
    rep = C.summarise(rs)
    t = rep["total"]
    assert t["passed"] == t["passed_in_cycle"] + t["passed_via_established"] and t["reached_cycle"] <= t["cases"] and set(rep["by_family"]) == {"CS08", "CS09", "CS10"}
