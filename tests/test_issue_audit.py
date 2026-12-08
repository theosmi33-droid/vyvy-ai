"""The audit of the repository's own issues: a closed ticket is not a fixed defect, duplicates are named, every ticket has class, owner, priority and an evidence status."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import issue_audit as ia  # noqa: E402


def issue(n, title, state="OPEN", closed=""):
    return {"number": n, "title": title, "state": state, "createdAt": "2026-12-01T00:00:00Z", "closedAt": closed, "comments": []}


def test_classes_owners_and_evidence_of_each_kind_of_ticket():
    issues = [issue(1, "Kaggle training failed: x vyvy-7b-aaa", "CLOSED", "2026-12-02T00:00:00Z"), issue(2, "Adapter rejected: Bench LoRA (run 111)"), issue(3, "Adapter rejected: Bench LoRA (run 222)"), issue(4, "Weekly report 2026-W48"),
              issue(5, "Weekly report 2026-W49"), issue(6, "Upstream: Heap buffer overflow in remote, unauthenticated request (ggml-org/whisper.cpp#4229)", "CLOSED", "2026-12-07T00:00:00Z"),
              issue(7, "Upstream: Something else (a/b#1)", "CLOSED", "2026-12-07T00:00:00Z"), issue(8, "Loop health: base_stuck"), issue(9, "Watch does not report adapters rejected by Bench LoRA runs"), issue(10, "etwas ganz anderes")]
    rep = ia.audit(issues, [], tickets={"6": {"result": "Lauf 47833271254 reproduziert"}})
    by = {r["number"]: r for r in rep["issues"]}
    assert by[1]["class"] == "training_alert" and by[1]["evidence"] == "ungeprüft" and by[1]["owner"] == "Research Controller"  # closed, no named run or test: not shown to be fixed
    assert by[6]["evidence"] == "nachgewiesen" and by[6]["priority"] == "P1" and "sicherheit" in by[6]["flags"]
    assert by[7]["evidence"] == "ungeprüft" and by[8]["evidence"] == "veraltet" and by[4]["evidence"] == "informativ" and by[9]["class"] == "pipeline_defect" and by[10]["class"] == "unklassifiziert"
    assert by[3]["duplicate_of"] == 2 and by[2]["duplicate_of"] is None and by[5]["duplicate_of"] is None  # reports with different weeks are not duplicates; the same alert type with other run numbers is
    assert rep["summary"]["closed_without_evidence"] == [1, 7] and rep["summary"]["security"] == [6] and "Ein geschlossenes Ticket gilt nicht" in ia.markdown(rep)


def test_pull_requests_are_listed_with_their_merge_state():
    rep = ia.audit([], [{"number": 3, "title": "x", "state": "MERGED", "mergedAt": "2026-12-01", "headRefName": "b"}, {"number": 4, "title": "y", "state": "CLOSED", "mergedAt": None, "headRefName": "c"}])
    assert [(p["number"], p["merged"]) for p in rep["pull_requests"]] == [(3, True), (4, False)]
