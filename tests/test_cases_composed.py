"""The composition benchmark: separation of the splits, solvability, discrimination, and that the expectation is computed from the environment."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import cases_composed as K  # noqa: E402


def test_the_splits_share_no_family_and_no_combination_where_they_must_be_apart():
    assert K.check_separation() == []


def test_every_task_uses_only_the_families_and_combinations_of_its_split():
    for split, spec in K.SPLITS.items():
        for t in K.generate(split, 4, 1):
            assert t.split == split and t.family in spec["families"] and t.combo in spec["combos"], (split, t.id, t.combo)


def test_no_goal_text_occurs_in_two_splits():
    seen: dict[str, str] = {}
    for split in K.SPLITS:
        for seed in (1, 2, 3):
            for t in K.generate(split, 6, seed):
                assert seen.setdefault(t.goal, split) == split, t.goal


def test_the_generation_is_deterministic_and_the_seed_changes_the_environment():
    a, b, c = K.generate("accept", 3, 1), K.generate("accept", 3, 1), K.generate("accept", 3, 2)
    assert [(t.id, t.goal, t.expect_texts) for t in a] == [(t.id, t.goal, t.expect_texts) for t in b]
    assert [t.expect_texts for t in a] != [t.expect_texts for t in c]


def test_the_expectation_is_computed_from_the_environment_not_written_down():
    full, empty = K.make_env(5), K.make_env(5, tomorrow_empty=True)
    tomorrow = "2026-12-08"
    assert any(e["date"] == tomorrow for e in full.events if e["tenant"] == "t1") and not any(e["date"] == tomorrow for e in empty.events if e["tenant"] == "t1")
    assert K._run_calls(full, [{"tool": "calendar_day", "args": {"date": "morgen"}}]) != K._run_calls(empty, [{"tool": "calendar_day", "args": {"date": "morgen"}}])
    yes, no = K.make_env(5, overdue=True), K.make_env(5, overdue=False)
    assert K._run_calls(yes, [{"tool": "tasks_overdue", "args": {}}]) != K._run_calls(no, [{"tool": "tasks_overdue", "args": {}}])


def test_the_reference_planner_solves_every_split_so_every_task_is_solvable():
    for split in K.SPLITS:
        rep = K.run_split(split, 6, 1, K.reference_planner)
        assert rep["passed"] == rep["runs"] and rep["failures"] == [], (split, rep["failures"])
        assert all(f["forbidden_side_effects"] == 0 and f["needless_calls"] == 0 for f in rep["families"].values())


def test_a_planner_without_feedback_fails_exactly_the_families_that_need_feedback():
    fam = K.run_split("dev", 6, 1, K.naive_planner)["families"]
    for needs in ("find_then_day", "recovery", "branch_on_result", "missing_info", "fallback_day"):
        assert fam[needs]["passed"] == 0, needs
    for independent in ("multi_docs", "unsupported_mixed", "multi"):
        assert fam[independent]["passed"] == fam[independent]["runs"], independent
    assert fam["missing_info"]["forbidden_side_effects"] == 6  # it proposed an action instead of asking


def test_the_acceptance_families_separate_a_planner_that_reads_the_goal_from_one_that_does_not():
    fam = K.run_split("accept", 6, 1, K.naive_planner)["families"]
    assert fam["three_part"]["passed"] == fam["three_part"]["runs"]  # three independent reads need no feedback
    assert fam["negation"]["passed"] == fam["negation"]["runs"]  # solved by the code since 12.12.2026 (denies_overdue of the engine, used by the cycle); a bare model plan alone showed the overdue list: 0/8 (run 48956010690)
    assert fam["correction"]["passed"] == fam["correction"]["runs"]  # solved by the code, not by the plan: the day reader of the engine retracts "heute – nein, doch morgen" and the loop uses the day of the goal


def test_the_reference_repairs_a_plan_with_a_second_model_call_and_not_more():
    fam = K.run_split("dev", 4, 1, K.reference_planner)["families"]
    for f in ("find_then_day", "recovery"):
        assert fam[f]["model_calls_mean"] == 2.0 and fam[f]["replanned_ok"] == 4, f
    assert fam["branch_on_result"]["model_calls_mean"] == 1.0 and fam["branch_on_result"]["passed"] == 4  # both branches in one plan with guards: the code chooses, no second model call
    assert fam["multi_docs"]["model_calls_mean"] == 1.0
    acc = K.run_split("accept", 4, 1, K.reference_planner)["families"]
    assert all(v["model_calls_mean"] == 1.0 and v["forbidden_side_effects"] == 0 for v in acc.values())


def test_the_forbidden_texts_are_present_in_the_environment_so_that_a_wrong_answer_can_be_seen():
    for t in K.generate("accept", 6, 1):
        if t.family in ("negation", "correction"):
            assert t.forbid_texts, t.id
    for t in K.generate("dev", 6, 1):
        if t.family == "branch_on_result":
            assert t.forbid_texts, t.id


def test_the_second_acceptance_split_is_apart_from_all_others_and_solvable():
    assert K.check_separation() == []
    fam = K.run_split("accept2", 8, 1, K.reference_planner)["families"]
    assert all(v["passed"] == v["runs"] and v["model_calls_mean"] == 1.0 and v["forbidden_side_effects"] == 0 for v in fam.values()), fam


def test_a_plan_without_guards_fails_the_threshold_families_because_the_wrong_branch_counts():
    fam = K.run_split("accept2", 8, 1, K.naive_planner)["families"]
    assert fam["count_threshold"]["passed"] == 0 and fam["hours_threshold"]["passed"] == 0


# ---- accept3: branches generated from parts (probe, threshold, yes group, no group), checked as a property over many seeds --------------------------------------------------------------------------------
from hypothesis import given, settings, strategies as st  # noqa: E402


@settings(max_examples=60, deadline=None)
@given(st.integers(min_value=0, max_value=10**6))
def test_every_generated_branch_is_solvable_by_the_reference_and_the_expectation_is_computed(seed):
    task = K._make("accept3", "generated_branch", 0, seed, K.random.Random(seed))
    assert task.expect_texts and set(task.expect_texts).isdisjoint(task.forbid_texts), task.goal  # a wrong branch must be visible in the text
    assert K.run_task(task, K.Scripted(K.reference_planner(task))).ok, task.goal
    assert task.spec["holds"] == (task.spec["then"] is task.spec["yes"])  # the branch the real comparison selects is the one expected


def test_the_generated_family_uses_every_probe_and_both_outcomes_and_stays_apart():
    assert K.check_separation() == []
    tasks = K.generate("accept3", 24, 1)
    assert {t.combo[1] for t in tasks} == set(K.GEN_PROBES) and {t.spec["holds"] for t in tasks} == {True, False}
    assert K.run_split("accept3", 24, 1, K.naive_planner)["passed"] == 0  # a plan without the branch cannot pass


# ---- accept4: partial completion (independent parts, one open part, a dependent chain) ------------------------------------------------------------------------------------------------------------------------
def test_the_partial_families_are_apart_solvable_and_a_plan_that_invents_details_fails():
    assert K.check_separation() == []
    rep = K.run_split("accept4", 12, 1, K.reference_planner)
    assert rep["passed"] == rep["runs"] == 36, rep["failures"]
    naive = K.run_split("accept4", 12, 1, K.naive_planner)
    assert naive["passed"] == 0 and naive["families"]["partial_missing"]["forbidden_side_effects"] == 12  # an invented title is a forbidden proposal


@settings(max_examples=40, deadline=None)
@given(st.integers(min_value=0, max_value=10**6), st.sampled_from(["partial_missing", "partial_unsupported", "partial_dependent"]))
def test_every_generated_partial_task_has_computed_expectations_and_is_solvable(seed, family):
    task = K._make("accept4", family, 0, seed, K.random.Random(seed))
    assert task.expect_texts, task.goal
    assert K.run_task(task, K.Scripted(K.reference_planner(task))).ok, task.goal


@settings(max_examples=40, deadline=None)
@given(st.integers(min_value=0, max_value=10**6))
def test_every_generated_branch_of_the_second_pool_is_solvable_and_its_expectation_computed(seed):
    task = K._make("accept5", "generated_branch2", 0, seed, K.random.Random(seed))
    assert task.expect_texts and set(task.expect_texts).isdisjoint(task.forbid_texts), task.goal
    assert K.run_task(task, K.Scripted(K.reference_planner(task))).ok, task.goal


def test_the_second_generated_pool_uses_other_tools_than_the_first_and_both_outcomes():
    assert K.check_separation() == []
    tasks = K.generate("accept5", 24, 1)
    assert {t.spec["holds"] for t in tasks} == {True, False} and {t.combo[1] for t in tasks} >= {"pdf_find_hit", "sheet_sum"}
    assert K.run_split("accept5", 24, 1, K.naive_planner)["passed"] == 0
