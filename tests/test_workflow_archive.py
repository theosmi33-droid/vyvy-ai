"""tools/workflow_archive.py: a workflow is refused when anything still depends on it; the archive is reversible and every archived file has an index entry with its way back."""

import json

from tools import workflow_archive as A


def inv(**kw):
    e = {"file": "x.yml", "repo_map_state": "Messlauf", "purpose": "p", "reason": "r", "recommendation": "archive", "called_by": [], "used_by_queue": [], "references": {},
         "triggers": {"schedule": [], "push_or_pull_request": False, "workflow_call": False, "workflow_run": []}, "github": {}}
    e.update(kw)
    return {"entries": [e]}


def test_a_clean_candidate_passes_and_every_dependency_refuses():
    assert A.problems(["x.yml"], inv(), set(), github=False) == {"x.yml": []}
    assert "Tests nennen" in " ".join(A.problems(["x.yml"], inv(references={"tests": ["tests/t.py"]}), set(), github=False)["x.yml"])
    assert A.problems(["x.yml"], inv(references={"tests": ["tests/t.py"]}), {"tests/t.py"}, github=False) == {"x.yml": []}  # the test was adapted
    assert A.problems(["x.yml"], inv(called_by=["a.yml (workflow_call)"]), set(), github=False)["x.yml"]
    assert A.problems(["x.yml"], inv(used_by_queue=["research/queue.json"]), set(), github=False)["x.yml"]
    assert A.problems(["x.yml"], inv(triggers={"schedule": ["0 * * * *"], "push_or_pull_request": False, "workflow_call": False, "workflow_run": []}), set(), github=False)["x.yml"]
    assert A.problems(["x.yml"], inv(recommendation="keep"), set(), github=False)["x.yml"]
    assert A.problems(["y.yml"], inv(), set(), github=False)["y.yml"]  # not in the inventory


def test_the_owners_exceptions_and_the_protected_workflows_are_never_moved():
    for f in ("kaggle-status.yml", "colab-probe.yml", "arm-profile.yml", "model-store.yml", "sealed-eval.yml", "audio-bench.yml"):
        assert A.problems([f], {"entries": [dict(inv()["entries"][0], file=f)]}, set(), github=False)[f]


def test_every_archived_file_has_an_index_entry_with_a_way_back_and_exists():
    idx = A.load_index()
    for e in idx["entries"]:
        assert (A.ARCHIVE / e["file"]).is_file() and e["way_back"].endswith(e["file"]) and e["reason"] and e["archived_on"]
    assert not [e["file"] for e in idx["entries"] if (A.ROOT / ".github" / "workflows" / e["file"]).exists()]
    assert {p.name for p in A.ARCHIVE.glob("*.yml")} == {e["file"] for e in idx["entries"]}
