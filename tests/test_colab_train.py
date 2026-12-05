"""1.5B trains on one Colab T4, 7B stays on Kaggle.

    python -m pytest tests/test_colab_train.py
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import collect  # noqa: E402
import kaggle_job  # noqa: E402
import plan_train  # noqa: E402

SHA = "a" * 40
SMALL = "Qwen/Qwen2.5-1.5B-Instruct"
LARGE = "Qwen/Qwen2.5-7B-Instruct"


def _script(tmp_path, **kw) -> str:
    args = dict(repo="owner/vyvy-ai", commit=SHA, base=SMALL, name="vyvy-1.5b-dabc", epochs=4,
                sweep="rank=16;lr=2e-4", budget=60)
    args.update(kw)
    return kaggle_job.write_colab_job(tmp_path / "colab_train.py", **args).read_text(encoding="utf-8")


def test_colab_script_is_the_kaggle_entry_for_one_gpu(tmp_path):
    text = _script(tmp_path)
    assert 'OUT = "/content/out"' in text and "/kaggle/working" not in text
    assert "GPUS = 1" in text
    assert text.rstrip().endswith('sh("tar", "-czf", "/content/out.tgz", "-C", OUT, ".")')
    compile(text, "colab_train.py", "exec")


def test_colab_training_stops_at_its_budget(tmp_path):
    """21.11.2026: the budget only kept a second config from starting; one config ran past the
    Colab session and the job limit once the data had doubled."""
    text = _script(tmp_path, budget=100)
    assert 'STOP = "100"' in text and 'BUDGET = "100"' in text


def test_the_1_5b_plan_fits_the_colab_job():
    budget = plan_train.PLANS[SMALL]["budget"]
    assert budget <= kaggle_job.COLAB_BUDGET_MAX
    text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "train-colab.yml").read_text()
    limit = int(text.split("timeout-minutes:", 1)[1].split()[0])
    assert budget + 60 <= limit, "setup, export and GGUF conversion need about an hour besides training"


@pytest.mark.parametrize("budget", [0, kaggle_job.COLAB_BUDGET_MAX + 1])
def test_colab_budget_stays_inside_a_free_session(tmp_path, budget):
    with pytest.raises(SystemExit):
        _script(tmp_path, budget=budget)


def test_colab_script_checks_like_kaggle(tmp_path):
    with pytest.raises(SystemExit):
        _script(tmp_path, commit="main")
    with pytest.raises(SystemExit):
        _script(tmp_path, sweep="rank=16; rm -rf /")


def test_plans_say_where_they_run():
    assert plan_train.PLANS[SMALL]["where"] == "colab"
    assert plan_train.PLANS[SMALL]["budget"] <= kaggle_job.COLAB_BUDGET_MAX
    assert plan_train.PLANS[SMALL]["gpus"] == 1 and not plan_train.PLANS[SMALL]["gpus_after_7b"]
    assert plan_train.PLANS[LARGE]["where"] == "kaggle"
    assert set(plan_train.WORKFLOW) == {p["where"] for p in plan_train.PLANS.values()}


def test_failure_titles_name_the_platform():
    assert collect.failure_title("colab/1.5b", "vyvy-1.5b-dabc", []).startswith("Colab training failed:")
    assert collect.failure_title("u/vyvy-train-x", "n", []).startswith("Kaggle training failed:")


@pytest.fixture
def scheduler(monkeypatch):
    started: list[str] = []
    monkeypatch.setattr(collect, "any_kernel_running", lambda: False)
    monkeypatch.setattr(collect, "synth_waiting", lambda now=None: False)
    monkeypatch.setattr(collect, "synth_done", lambda now=None: True)
    monkeypatch.setattr(collect, "open_failure", lambda repo, kid, name: False)
    monkeypatch.setattr(collect, "summary", lambda text: None)
    monkeypatch.setattr(collect, "sealed_ready", lambda repo: (True, "passed"))
    monkeypatch.setattr(collect, "colab_busy", lambda repo: False)
    monkeypatch.setattr(collect, "no_gpu_wait", lambda repo, kid, now=None: "")
    monkeypatch.setattr(collect, "pilots_first", lambda: "")  # the own-pilots gate reads the real research state; its own test is below
    monkeypatch.setattr(plan_train, "plan", lambda base, epochs=4: {**plan_train.PLANS[base], "name": "n"})
    # The loop lock is open here; its own tests are in test_improve_loop.py.
    monkeypatch.setattr(collect.loop_guard, "load_state", lambda: {"mode": "one_round"})
    monkeypatch.setattr(collect.loop_guard, "release_history", lambda repo: [])
    monkeypatch.setattr(collect.loop_guard, "small_verdict_on_same_data", lambda repo: None)
    monkeypatch.setattr(collect.loop_guard, "gate", lambda *a, **k: (True, "open"))
    # The training data covers every intent here; its own tests are in test_train_coverage.py.
    monkeypatch.setattr(collect.train_coverage, "check", lambda *a, **k: (True, "covered"))

    def run(*args, check=True):
        if args[:3] == ("gh", "workflow", "run"):
            started.append(f"{args[3]} {args[-1]}")
        return ""

    monkeypatch.setattr(collect, "run", run)
    return started


def test_scheduler_starts_kaggle_and_colab_side_by_side(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train-colab.yml base={SMALL}", f"train.yml base={LARGE}"]


def test_a_running_kaggle_kernel_does_not_hold_colab(scheduler, monkeypatch):
    monkeypatch.setattr(collect, "any_kernel_running", lambda: True)
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train-colab.yml base={SMALL}"]


def test_scheduler_starts_colab_when_only_1_5b_is_missing(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: "done" if base == LARGE else None)
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train-colab.yml base={SMALL}"]


def test_an_open_kaggle_failure_does_not_hold_colab(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect, "open_failure", lambda repo, kid, name: not kid.startswith("colab/"))
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train-colab.yml base={SMALL}"]


def test_a_running_kernel_delays_the_synthesis_but_not_colab_later(scheduler, monkeypatch):
    monkeypatch.setattr(collect, "any_kernel_running", lambda: True)
    monkeypatch.setattr(collect, "synth_done", lambda now=None: False)
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    collect.schedule("owner/vyvy-ai", "u")
    # New teacher sentences are coming; training now would be trained again.
    assert scheduler == []


def test_a_closed_loop_lock_starts_nothing(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect, "synth_done", lambda now=None: False)
    monkeypatch.setattr(collect.loop_guard, "gate", lambda *a, **k: (False, "paused"))
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == []


def test_the_lock_can_hold_7b_alone(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect.loop_guard, "gate", lambda state, history, base, *a, **k: (base == SMALL, "7B waits"))
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train-colab.yml base={SMALL}"]


def test_a_colab_plan_running_on_kaggle_is_not_started_twice(scheduler, monkeypatch):
    monkeypatch.setattr(collect, "any_kernel_running", lambda: True)
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect, "same_plan_on_kaggle", lambda owner, base: base == SMALL)
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == []


def test_another_kernel_on_kaggle_does_not_hold_the_colab_plan(scheduler, monkeypatch):
    monkeypatch.setattr(collect, "any_kernel_running", lambda: True)
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect, "same_plan_on_kaggle", lambda owner, base: False)
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train-colab.yml base={SMALL}"]


def test_no_training_before_the_sealed_check_passed(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect, "sealed_ready", lambda repo: (False, "running"))
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == []


@pytest.mark.parametrize("busy", [True, None])
def test_a_colab_run_not_done_or_unreadable_starts_no_second(scheduler, monkeypatch, busy):
    # 21.11.2026: every heartbeat started a new Colab run while one was training.
    said: list[str] = []
    monkeypatch.setattr(collect, "summary", said.append)
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect, "colab_busy", lambda repo: busy)
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train.yml base={LARGE}"]  # Kaggle unchanged
    assert any(("training already" if busy else "not readable") in s for s in said)


def _gh(monkeypatch, code: int, out: str) -> None:
    monkeypatch.setattr(collect.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a[0], code, out, "boom"))


@pytest.mark.parametrize("status, busy", [
    ("in_progress", True), ("queued", True), ("waiting", True), ("pending", True), ("requested", True),
    ("completed", False)])
def test_every_run_not_completed_counts_as_busy(monkeypatch, status, busy):
    _gh(monkeypatch, 0, json.dumps([{"status": "completed"}, {"status": status}]))
    assert collect.colab_busy("o/r") is busy


@pytest.mark.parametrize("code, out", [(1, ""), (0, ""), (0, "not json"), (0, "{}")])
def test_an_unreadable_answer_is_none_never_free(monkeypatch, code, out):
    _gh(monkeypatch, code, out)
    assert collect.colab_busy("o/r") is None


def test_nothing_running_starts_colab_as_before(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: "done" if base == LARGE else None)
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train-colab.yml base={SMALL}"]


def _gh_issues(monkeypatch, antwort: str):
    gesehen: list[tuple] = []

    def run(*args, check=True):
        gesehen.append(args)
        return antwort if args[:3] == ("gh", "issue", "list") else ""

    monkeypatch.setattr(collect, "run", run)
    monkeypatch.setattr(collect, "summary", lambda text: None)
    return gesehen


def test_a_second_failure_of_the_same_plan_holds_the_next_start(monkeypatch):
    # 21.11.2026: after a dropped Colab connection the queued run trained again at once.
    gesehen = _gh_issues(monkeypatch, "17 OPEN\n")
    collect.report_failure("o/r", "colab/1.5b", ["Colab connection lost after 127 min"], [], "vyvy-1.5b-x")
    kommentar = [a for a in gesehen if a[:3] == ("gh", "issue", "comment")]
    assert kommentar and kommentar[0][3] == "17"
    text = kommentar[0][kommentar[0].index("--body") + 1]
    assert collect.RETRY_NOTE in text and collect.FAILED_AGAIN in text and "after 127 min" in text
    assert not [a for a in gesehen if a[:3] == ("gh", "issue", "create")]


def test_a_closed_issue_is_not_commented(monkeypatch):
    gesehen = _gh_issues(monkeypatch, "17 CLOSED\n")
    collect.report_failure("o/r", "colab/1.5b", ["Colab run failed"], [], "vyvy-1.5b-x")
    assert not [a for a in gesehen if a[:3] in (("gh", "issue", "comment"), ("gh", "issue", "create"))]


def test_colab_plan_waits_for_a_fix_like_collect():
    text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "train-colab.yml").read_text(encoding="utf-8")
    plan = text[text.index("Plan (Colab only"):text.index("Holdout lock")]
    assert "collect.open_failure(" in plan and "mark=False" in plan and "KID=\"colab/$size\"" in plan
    assert plan.index("collect.open_failure(") < plan.index("tools/sealed_gate.py"), "before any GPU-bound check"
    report = text[text.index("- name: Report a failed run"):]
    assert "Connection was lost" in report and "TRAIN_START" in report
    # The job time limit ends a run as cancelled; it must still be reported (21.11.2026).
    kopf = report[:report.index("run: |")]
    assert "cancelled()" in kopf and "JOB_STATUS: ${{ job.status }}" in kopf
    assert "Colab run cancelled" in report
    # The assignment of the GPU is logged and named (21.11.2026: Service Unavailable).
    schritt = text[text.index("- name: Train on a Colab T4"):text.index("- name: Publish the candidate")]
    assert 'new -s "$session" --gpu T4 2>&1 | tee colab.log' in schritt and "tee -a colab.log" in schritt
    assert "cause = collect.NO_GPU_NOTE" in report and "collect.report_no_gpu(" in report
    train = text[text.index("- name: Train on a Colab T4"):text.index("- name: Publish the candidate")]
    assert train.index("TRAIN_START") < train.index("colab --auth adc new")


def test_the_plan_reads_but_never_marks_the_retry(monkeypatch):
    """Collect marks the one retry before it starts the run; the Plan step must not
    see that mark as its own and hold the retry it was started for."""
    gesehen: list[tuple] = []

    def run(*args, check=True):
        gesehen.append(args)
        if args[:3] == ("gh", "issue", "list"):
            return "17\n"
        return ""  # no Collect note yet

    monkeypatch.setattr(collect, "run", run)
    assert collect.open_failure("o/r", "colab/1.5b", "n", mark=False) is False
    assert not [a for a in gesehen if a[:3] == ("gh", "issue", "comment")]


def _issue_gh(monkeypatch, liste: str, kommentare: str):
    gesehen: list[tuple] = []

    def run(*args, check=True):
        gesehen.append(args)
        if args[:3] == ("gh", "issue", "list"):
            return liste
        if args[:3] == ("gh", "issue", "view"):
            return kommentare
        return ""

    monkeypatch.setattr(collect, "run", run)
    monkeypatch.setattr(collect, "summary", lambda text: None)
    return gesehen


def test_the_plan_step_runs_the_retry_collect_just_marked(monkeypatch):
    """21.11.2026, run 44941015097: Collect's retry note made the Plan step skip that retry."""
    _issue_gh(monkeypatch, "18\n", collect.RETRY_NOTE + " If it fails again, the run waits for a fix.")
    assert collect.open_failure("o/r", "colab/1.5b", "n", mark=False) is False
    _issue_gh(monkeypatch, "18\n", f"{collect.FAILED_AGAIN} x. {collect.RETRY_NOTE}")
    assert collect.open_failure("o/r", "colab/1.5b", "n", mark=False) is True


def test_a_refused_gpu_has_its_own_issue_and_uses_no_retry(monkeypatch):
    from datetime import datetime, timezone
    gesehen = _issue_gh(monkeypatch, "", "")
    collect.report_no_gpu("o/r", "colab/1.5b", datetime(2026, 11, 21, 19, 25, tzinfo=timezone.utc))
    neu = [a for a in gesehen if a[:3] == ("gh", "issue", "create")]
    assert neu and neu[0][neu[0].index("--title") + 1] == "Colab assigned no GPU: colab/1.5b"
    assert "at 2026-11-21T19:25:00Z" in neu[0][neu[0].index("--body") + 1]
    gesehen = _issue_gh(monkeypatch, "21\n", "")
    collect.report_no_gpu("o/r", "colab/1.5b")
    assert [a for a in gesehen if a[:3] == ("gh", "issue", "comment")] and \
        not [a for a in gesehen if a[:3] == ("gh", "issue", "create")]


def test_colab_is_asked_again_after_the_waiting_time(monkeypatch):
    from datetime import datetime, timezone
    _issue_gh(monkeypatch, "21\n", "Colab assigned no GPU at 2026-11-21T19:25:00Z; Collect asks again after 6 h.")
    frueh = collect.no_gpu_wait("o/r", "colab/1.5b", now=datetime(2026, 11, 21, 21, 0, tzinfo=timezone.utc))
    assert "next try after 22.11. 01:25 UTC" in frueh
    assert collect.no_gpu_wait("o/r", "colab/1.5b", now=datetime(2026, 11, 22, 1, 30, tzinfo=timezone.utc)) == ""
    _issue_gh(monkeypatch, "", "")
    assert collect.no_gpu_wait("o/r", "colab/1.5b") == ""


def test_the_scheduler_waits_after_a_refused_gpu(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect, "no_gpu_wait", lambda repo, kid, now=None: "Colab assigned no GPU at 19:25 UTC")
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train.yml base={LARGE}"]  # Kaggle unchanged


def test_the_plan_step_also_waits_after_a_refused_gpu():
    text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "train-colab.yml").read_text()
    plan = text[text.index("Plan (Colab only"):text.index("Holdout lock")]
    assert "collect.no_gpu_wait(" in plan and plan.index("collect.no_gpu_wait(") < plan.index("tools/sealed_gate.py")
    publish = text[text.index("- name: Publish the candidate"):text.index("- name: Report a failed run")]
    assert "collect.close_no_gpu(" in publish


def test_no_training_while_an_intent_has_no_training_lines(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect.train_coverage, "check", lambda *a, **k: (False, "short: tasks_search 0"))
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == []


def test_waiting_own_pilots_hold_back_a_new_kaggle_run_but_not_a_colab_run(scheduler, monkeypatch):
    monkeypatch.setattr(plan_train, "trained_release", lambda repo, base: None)
    monkeypatch.setattr(collect, "pilots_first", lambda: "own pilots first: T-205")
    collect.schedule("owner/vyvy-ai", "u")
    assert scheduler == [f"train-colab.yml base={SMALL}"]
