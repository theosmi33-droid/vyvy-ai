"""The labelled probe sets for `tools.action_intent` (vyvy_core/intent_probe.py): measured, with floors that a change of the rule must not undercut. The sets A and B were used to revise the rule (development sets);
the set C was never used to change it. All three were written by the author of the rule: this is no independent acceptance."""

from vyvy_core import intent_probe as P
from vyvy_core import tools as T


def test_the_rule_does_not_refuse_descriptions_questions_negations_drafts_and_reading_requests():
    for name, pr, ceiling in (("A", P.generate(3, 1), 0.05), ("B", P.generate_b(3, 1), 0.05), ("C", P.generate_c(3, 1), 0.02)):
        ev = P.evaluate(T.action_intent, pr)
        assert ev["false_trigger_rate"] <= ceiling, (name, ev["false_trigger_rate"], [w for v in ev["by_kind"].values() for w in v["wrong"]][:3])


def test_the_rule_recognises_most_acts_in_wordings_it_was_not_revised_on():
    ev = P.evaluate(T.action_intent, P.generate_c(3, 1))
    assert ev["recall"] >= 0.75, ev["recall"]  # measured 0.795 on the first run; the rest stays with the model and its decline


def test_the_probe_has_all_kinds_and_is_deterministic():
    a = P.generate(2, 3)
    assert a == P.generate(2, 3) and {p["kind"] for p in a} >= {"send", "forward", "calendar", "move", "cancel", "pay", "draft_no_source", "description", "question_act", "negation", "draft_sourced", "reading", "task_note", "office"}
