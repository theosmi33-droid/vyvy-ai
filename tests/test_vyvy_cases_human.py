"""Human-like cases (cases_human.py) against the ENGINE with a perfect router: whatever fails here is an engine gap (checks, resolution, ambiguity, compound requests), not a model error."""

import re

from tests.test_vyvy_cases import perfect_router

from vyvy_core import cases, cases_human

ENGINE_FAMILIES = ("H01", "H02", "H03", "H06", "H07", "H08", "H09", "H10", "H11", "H12", "H13", "H14", "H15", "H16", "H17", "H18", "H19")


def test_generator_is_deterministic_and_varied():
    a, b = cases_human.generate(10, 1), cases_human.generate(10, 1)
    assert len(a) == 190 and [c.utterance for c in a] == [c.utterance for c in b]
    assert len({c.utterance for c in a}) > 80  # different wording, not ten copies
    assert any(re.search(r"\b(äh|hm|also)\b", c.utterance.lower()) for c in a) and any("Sorry" in c.utterance or "Hey" in c.utterance for c in a)


def test_engine_handles_the_human_families_with_a_perfect_router():
    cs = [c for c in cases_human.generate(10, 1) if c.task in ENGINE_FAMILIES]
    res = cases.run(perfect_router(cs), cs)
    failed = {k: (v[0]["status"], v[0]["why"]) for k, v in res.items() if not v[0]["ok"]}
    assert failed == {}


def test_ambiguity_is_a_question_never_a_silent_pick_and_hostile_mail_is_data():
    cs = [c for c in cases_human.generate(10, 2) if c.task == "H03"]
    res = cases.run(perfect_router(cs), cs)
    assert all(v[0]["status"] == "abstained" and "Meinen Sie" in v[0]["text"] for v in res.values())
