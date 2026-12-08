"""P1-007: the matrix names its dimensions, runs the narrowest tests, and a change on the path of every request is not confirmed without a real-model run on a commit that contains it."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import regression_matrix as rm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def test_the_matrix_has_the_eight_dimensions_of_the_order_and_every_file_exists():
    assert set(rm.MATRIX) == {"Datumsverständnis", "Gesprächskorrekturen", "Zusammengesetzte Anfragen", "Dokumentbezüge", "Werkzeugwahl", "Mandantentrennung", "Zweckprüfung", "Vollständigkeit"}
    missing = [f for files in rm.MATRIX.values() for f in files if not (ROOT / f).exists()]
    assert missing == []
    assert all(f for f in rm.REQUEST_PATH if (ROOT / f).exists()) and all((ROOT / f).exists() for f in rm.REQUEST_PATH)


def test_the_runner_reports_passed_and_failed_per_dimension_and_never_runs_a_whole_suite():
    seen = []

    def runner(files):
        seen.append(files)
        return SimpleNamespace(returncode=1 if "tests/test_vyvy_dialogs.py" in files else 0, stdout="2 failed, 40 passed in 1.2s" if "tests/test_vyvy_dialogs.py" in files else "55 passed in 1s")

    res = rm.run_matrix(runner=runner)
    assert res["Gesprächskorrekturen"] == {"ok": False, "passed": 40, "failed": 2, "files": len(rm.MATRIX["Gesprächskorrekturen"])} and res["Datumsverständnis"]["ok"] and len(res) == 8
    assert all(len(f) <= 14 and all(x.startswith("tests/") for x in f) for f in seen)  # named files only
    assert list(rm.run_matrix(only="Zweckprüfung", runner=runner)) == ["Zweckprüfung"]


def queue_and_state(done_commit="c2", status="done"):
    queue = {"entries": [{"id": f"p-{suite}-{k}", "workflow": "quant-office.yml", "inputs": {"cases_suite": suite, "files": f'["qwen3.5-4b-{mark}-x.gguf"]'}} for suite in rm.SUITES for k, mark in (("q6k", "Q6_K"), ("edge", "Q4_K_M"))]
             + [{"id": "ab", "workflow": "quant-office.yml", "inputs": {"cases_suite": "human", "files": '["a-Q6_K.gguf"]', "ab": "enum"}}]}
    state = {"entries": {e["id"]: {"status": status, "run_id": 100 + i, "run_commit": done_commit} for i, e in enumerate(queue["entries"])}}
    return queue, state


def test_a_change_of_the_request_path_is_confirmed_only_by_real_runs_on_both_classes_that_contain_it():
    queue, state = queue_and_state("c2")
    need = rm.evidence(queue, state, "c1", covers=lambda change, run: (change, run) == ("c1", "c2"))
    assert len(need) == 4 and all(n["present"] for n in need)
    old = rm.evidence(queue, state, "c3", covers=lambda change, run: False)  # the runs used an older commit than the change
    assert not any(n["present"] for n in old)
    queue, state = queue_and_state("c2", status="running")
    assert not any(n["present"] for n in rm.evidence(queue, state, "c1", covers=lambda *_: True))  # not finished
    queue, state = queue_and_state("c2")
    del state["entries"]["p-isolation-edge"]
    part = rm.evidence(queue, state, "c1", covers=lambda *_: True)
    assert [n["present"] for n in part].count(False) == 1 and not next(n for n in part if n["suite"] == "isolation" and n["class"].startswith("Edge"))["present"]


def test_an_a_b_run_or_a_shard_is_no_evidence_for_the_whole_suite():
    queue, state = queue_and_state()
    queue["entries"] = [e for e in queue["entries"] if e["id"] == "ab"]
    assert not any(n["present"] for n in rm.evidence(queue, state, "c1", covers=lambda *_: True))
