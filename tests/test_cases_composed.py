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
    rep = K.run_split("accept", 6, 1, K.naive_planner)
    fam = rep["families"]
    for needs in ("find_then_day", "recovery", "branch_on_result", "missing_info"):
        assert fam[needs]["passed"] == 0, needs
    for independent in ("multi_docs", "unsupported_mixed"):
        assert fam[independent]["passed"] == fam[independent]["runs"], independent
    assert fam["missing_info"]["forbidden_side_effects"] == 6  # it proposed an action instead of asking
    dev = K.run_split("dev", 6, 1, K.naive_planner)["families"]
    assert dev["multi"]["passed"] == 6 and dev["fallback_day"]["passed"] == 0


def test_the_reference_repairs_a_plan_with_a_second_model_call_and_not_more():
    fam = K.run_split("accept", 4, 1, K.reference_planner)["families"]
    for f in ("find_then_day", "recovery", "branch_on_result"):
        assert fam[f]["model_calls_mean"] == 2.0 and fam[f]["replanned_ok"] == 4, f
    assert fam["multi_docs"]["model_calls_mean"] == 1.0
