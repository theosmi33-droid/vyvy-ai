"""Sammler für fertige Kaggle-Kerne: Statustext, Auswahl der Einträge, Mindestalter."""

from __future__ import annotations

import datetime as dt

from tools import training_collect as C


def test_the_status_text_is_read_conservatively():
    assert C.classify_status('"u/s" has status "KernelWorkerStatus.COMPLETE"') == "complete"
    assert C.classify_status("has status KernelWorkerStatus.ERROR") == "failed" and C.classify_status("CANCEL_ACKNOWLEDGED") == "failed"
    assert C.classify_status("has status RUNNING") == "running" and C.classify_status("") == "running" and C.classify_status("etwas anderes") == "running"


def test_only_dispatched_router_entries_older_than_the_minimum_age_are_candidates():
    now = dt.datetime(2026, 12, 12, 3, 0, tzinfo=dt.timezone.utc)

    def e(i, status, at, wf="router-train.yml"):
        return {"id": i, "status": status, "workflow": wf, "inputs": {"slug": f"vyvy-{i}", "base": "o/b", "base_rev": "a" * 40}, "history": [{"at": at, "status": "dispatched"}]}

    plan = {"entries": [e("A", "dispatched", "2026-12-12T00:21:00Z"), e("B", "dispatched", "2026-12-12T02:50:00Z"), e("C", "done", "2026-12-12T00:21:00Z"), e("D", "dispatched", "2026-12-12T00:21:00Z", wf="other.yml"),
                        {"id": "E", "status": "dispatched", "workflow": "router-train.yml", "history": []}]}
    got = C.candidates(plan, now, 20)
    assert [g["id"] for g in got] == ["A"] and got[0]["slug"] == "vyvy-A" and got[0]["base"] == "o/b"
