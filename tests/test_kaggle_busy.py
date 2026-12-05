"""Zwei Batch-GPU-Sitzungen je Konto: ein laufender Kernel sperrt die Forschungsbahn nicht, zwei tun es."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import kaggle_busy  # noqa: E402

LISTING = "ref,title\nu/a,a\nu/b,b\nu/c,c\n"


def test_slot_is_free_below_the_limit():
    assert kaggle_busy.slot_free([])
    assert kaggle_busy.slot_free(["u/a"])
    assert not kaggle_busy.slot_free(["u/a", "u/b"])


def test_busy_lists_running_and_queued_only():
    status = {"u/a": "RUNNING", "u/b": "COMPLETE", "u/c": "QUEUED"}
    assert kaggle_busy.busy(LISTING, lambda r: status[r]) == ["u/a", "u/c"]


def test_the_research_gate_asks_for_slots_not_for_an_empty_account():
    body = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "research-gpu.yml").read_text(encoding="utf-8")
    assert "kaggle_busy.py --slots" in body


def test_sessions_name_every_state_and_unreadable_ones_are_unknown():
    def status(r):
        if r == "u/c":
            raise RuntimeError("no")
        return {"u/a": 'has status "KernelWorkerStatus.RUNNING"', "u/b": 'has status "KernelWorkerStatus.QUEUED"'}[r]

    rows = kaggle_busy.sessions(LISTING, status)
    assert [(r["ref"], r["state"]) for r in rows] == [("u/a", "RUNNING"), ("u/b", "QUEUED"), ("u/c", "UNKNOWN")]
    assert kaggle_busy.state_of('x "KernelWorkerStatus.COMPLETE"') == "COMPLETE" and kaggle_busy.state_of("???") == "UNKNOWN"
