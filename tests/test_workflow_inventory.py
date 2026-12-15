"""tools/workflow_inventory.py: the recommendation follows fixed rules, protected and product workflows are never proposed for retirement, a workflow that tests name is disabled, not archived."""

import json

from tools import workflow_inventory as W


def entry(**kw):
    e = {"file": "old-measure.yml", "repo_map_state": "Messlauf", "triggers": {"schedule": [], "push_or_pull_request": False, "workflow_call": False, "workflow_run": []}, "called_by": [], "used_by_queue": [],
         "references": {}, "experiments": [], "github": {"last_run": "2026-12-01T00:00:00Z", "active_now": 0}, "required_status_check": False}
    e.update(kw)
    return e


def test_an_old_measurement_without_users_is_archived_and_one_that_tests_name_is_only_disabled():
    assert W.recommend(entry())[0] == "archive"
    assert W.recommend(entry(references={"tests": ["tests/test_x.py"]}))[0] == "disable"


def test_product_and_protected_workflows_and_automatic_triggers_are_kept():
    assert W.recommend(entry(file="tests.yml"))[0] == "keep"
    assert W.recommend(entry(file="sealed-eval.yml"))[0] == "keep"
    assert W.recommend(entry(file="audio-bench.yml"))[0] == "keep" and "Audio-Abnahme" in W.recommend(entry(file="audio-bench.yml"))[1]
    assert W.recommend(entry(triggers={"schedule": ["0 * * * *"], "push_or_pull_request": False, "workflow_call": False, "workflow_run": []}))[0] == "keep"
    assert W.recommend(entry(called_by=["a.yml (workflow_call)"]))[0] == "keep"
    assert W.recommend(entry(github={"last_run": None, "active_now": 1}))[0] == "keep"


def test_a_recent_run_means_in_work_and_is_kept():
    import datetime as dt

    now = dt.datetime.now(dt.timezone.utc).isoformat()
    assert W.recommend(entry(github={"last_run": now, "active_now": 0}))[0] == "keep"


def test_the_committed_inventory_covers_every_workflow_and_names_a_way_back_for_each_retirement():
    inv = json.loads((W.ROOT / "research" / "workflow_inventory.json").read_text(encoding="utf-8"))
    files = {p.name for p in W.WF.glob("*.yml") if not p.name.startswith("once-")}  # one-time workflows are removed after their use and need no inventory entry
    entry_files = {e["file"] for e in inv["entries"]}
    archived = {e["file"] for e in W.A.load_index()["entries"]} if hasattr(W, "A") else {p.name for p in (W.ROOT / "research" / "archive" / "workflows").glob("*.yml")}
    assert files <= entry_files and entry_files - files <= archived  # a workflow archived after the last build may still be in the inventory; a new one needs a new build
    for e in inv["entries"]:
        assert e["recommendation"] in ("keep", "merge", "disable", "archive") and e["reason"]
        if e["recommendation"] != "keep":
            assert e["way_back"] != "-"
