"""Ein ausgefallenes gh legt die Beobachtung nicht lahm: die REST-Schnittstelle springt ein, und wo nichts antwortet, steht UNKNOWN."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import gh_api  # noqa: E402


def test_rest_answers_when_gh_is_missing(monkeypatch):
    monkeypatch.setattr(gh_api.shutil, "which", lambda _n: None)
    monkeypatch.setattr(gh_api, "via_rest", lambda p: {"status": "completed", "conclusion": "success"})
    assert gh_api.api("repos/x/y/actions/runs/1") == ({"status": "completed", "conclusion": "success"}, "rest")
    assert gh_api.run_state(1) == "completed:success"


def test_nothing_answering_is_unknown_not_an_error(monkeypatch):
    monkeypatch.setattr(gh_api, "via_gh", lambda p: None)
    monkeypatch.setattr(gh_api, "via_rest", lambda p: None)
    assert gh_api.api("x") == (None, "none")
    assert gh_api.run_state(1) == "UNKNOWN" and gh_api.runs() is None


def test_a_raising_route_falls_through(monkeypatch):
    def boom(_p):
        raise OSError("no gh")

    monkeypatch.setattr(gh_api, "via_gh", boom)
    monkeypatch.setattr(gh_api, "via_rest", lambda p: {"workflow_runs": [{"id": 1, "name": "n", "display_title": "t", "status": "queued", "conclusion": None, "created_at": "c"}]})
    assert gh_api.runs()[0]["status"] == "queued"
