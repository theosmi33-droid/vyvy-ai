"""The training plan (tools/training_scheduler.py): an entry starts once, only when it is due and its predecessors are done, and only from a short allow list."""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import training_scheduler as S  # noqa: E402

T = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731


def entry(i, status="open", at="2026-12-12T00:20:00Z", deps=(), **inputs):
    return {"id": i, "status": status, "workflow": "router-train.yml", "inputs": {"mode": "push", "slug": "vyvy-router-x1", **inputs}, "not_before": at, "depends_on": list(deps), "hypothesis": "h", "success": "s", "abort": "a"}


def test_the_real_plan_is_valid_and_not_due_before_the_quota_week_starts():
    plan = S.load()
    assert all(S.valid(e) == [] for e in plan["entries"]) and len({e["id"] for e in plan["entries"]}) == len(plan["entries"])
    for e in plan["entries"]:  # the real plan changes its state while the plan is carried out (dispatched, done): the test asks about the PLAN as written, every entry that was not blocked on purpose is taken as open again
        if e["status"] != "blocked":
            e["status"], e["history"] = "open", []
    assert S.due(plan, T("2026-12-11T12:00:00Z")) is None and S.due(plan, T("2026-12-12T00:21:00Z"))["id"] == "TR-002"  # TR-001 (LFM, Umsatzgrenze der Lizenz) ist gesperrt, TR-002 (Apache-2.0) ist der Ersatz


def test_an_entry_is_due_once_and_a_dispatched_entry_is_not_started_again():
    plan = {"entries": [entry("A")]}
    assert S.due(plan, T("2026-12-12T01:00:00Z"))["id"] == "A"
    S.mark(plan, "A", "dispatched", now=T("2026-12-12T00:21:00Z"))
    assert S.due(plan, T("2026-12-19T00:21:00Z")) is None and plan["entries"][0]["history"][0]["status"] == "dispatched"


def test_an_entry_waits_for_its_predecessors_and_only_one_entry_is_returned():
    plan = {"entries": [entry("A", at="2026-12-12T00:20:00Z"), entry("B", at="2026-12-12T00:20:00Z", deps=["A"]), entry("C")]}
    assert S.due(plan, T("2026-12-13T00:00:00Z"))["id"] == "A"
    S.mark(plan, "A", "done")
    assert S.due(plan, T("2026-12-13T00:00:00Z"))["id"] == "B"


def test_what_is_not_on_the_allow_list_is_never_started():
    bad = entry("X")
    bad["workflow"] = "litert-onengine.yml"
    assert S.due({"entries": [bad]}, T("2027-01-01T00:00:00Z")) is None and "workflow not allowed" in S.valid(bad)[0]
    evil = entry("Y", slug="x; rm -rf")
    assert S.due({"entries": [evil]}, T("2027-01-01T00:00:00Z")) is None and any("slug" in w for w in S.valid(evil))
    nohyp = entry("Z")
    del nohyp["hypothesis"]
    assert S.due({"entries": [nohyp]}, T("2027-01-01T00:00:00Z")) is None  # no experiment without a hypothesis


def test_the_command_line_prints_the_due_entry_and_marks_it(tmp_path, capsys):
    p = tmp_path / "plan.json"
    p.write_text(json.dumps({"entries": [entry("A")]}), encoding="utf-8")
    assert S.main(["next", "--plan", str(p), "--now", "2026-12-12T01:00:00Z"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "A"
    assert S.main(["mark", "A", "dispatched", "--plan", str(p)]) == 0 and json.loads(p.read_text())["entries"][0]["status"] == "dispatched"
    assert S.main(["next", "--plan", str(p), "--now", "2026-12-12T01:00:00Z"]) == 0 and json.loads(capsys.readouterr().out) == {}


def test_a_blocked_entry_is_never_due_and_the_license_of_every_open_base_is_not_the_revenue_limited_one():
    plan = S.load()
    assert next(e for e in plan["entries"] if e["id"] == "TR-001")["status"] == "blocked"
    assert S.due({"entries": [{**entry("B"), "status": "blocked"}]}, T("2027-01-01T00:00:00Z")) is None
    for e in plan["entries"]:
        if e["status"] == "open":
            assert "LiquidAI" not in e["inputs"].get("base", ""), e["id"]  # LFM Open License: gewerbliche Nutzung nur unter 10 Mio. USD Jahresumsatz, Entscheidung des Eigentümers


def test_an_external_mix_must_lie_in_research_data():
    e = {**entry("X"), "inputs": {"mode": "push", "external": "research/data/massive_de_train_mix_v1.jsonl"}}
    assert S.valid(e) == []
    for bad in ("../x.jsonl", "research/data/x.json", "/etc/passwd", "research/data/../x.jsonl"):
        assert S.valid({**e, "inputs": {"mode": "push", "external": bad}}) == ["input not allowed: external"], bad


def _dispatched(slug="vyvy-x", at="2026-12-12T00:21:00Z", n=1):
    e = {**entry("A"), "status": "dispatched", "inputs": {"mode": "push", "slug": slug}, "history": [{"at": at, "status": "dispatched"} for _ in range(n)]}
    return {"entries": [e]}


def _run(title, status="completed", conclusion="failure", at="2026-12-12T00:22:00Z"):
    return {"displayTitle": title, "status": status, "conclusion": conclusion, "createdAt": at}


def test_a_start_that_failed_at_a_gate_makes_the_entry_due_again_but_a_success_or_a_running_start_does_not():
    plan = _dispatched()
    assert S.reconcile(plan, [_run("Router training push vyvy-x")]) and plan["entries"][0]["status"] == "open"
    for runs in ([_run("Router training push vyvy-x", conclusion="success")], [_run("Router training push vyvy-x", status="in_progress", conclusion="")], [],
                 [_run("Router training push other", conclusion="failure")], [_run("Router training push vyvy-x", at="2026-12-11T23:00:00Z")]):
        plan = _dispatched()
        assert S.reconcile(plan, runs) == [] and plan["entries"][0]["status"] == "dispatched", runs


def test_the_third_failed_start_ends_the_entry_as_failed():
    plan = _dispatched(n=3)
    S.reconcile(plan, [_run("Router training push vyvy-x")])
    assert plan["entries"][0]["status"] == "failed"
