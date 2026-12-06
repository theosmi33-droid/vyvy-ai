"""Leerlaufkontrolle: jeder Zustand hat einen Namen und einen Grund; Unbekanntes bleibt unbekannt."""

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import idle_audit  # noqa: E402

NOW = dt.datetime(2026, 12, 5, 12, 0, tzinfo=dt.timezone.utc)


def queue(*tasks):
    return {"tasks": [{"kind": "cpu_bench", "priority": 1, **t} for t in tasks]}


def state(**kw):
    base = {"tasks": {}, "tasks_blocked": {}, "active": None, "active_gpu": None, "last_heartbeat": "2026-12-05T11:50:00Z",
            "resources": {"kaggle": {"available": "yes", "free_min": 300, "checked": "x"}, "github-actions": {"available": "yes"}, "colab": {"available": "unknown"}}, "gpu": {}}
    base.update(kw)
    return base


def by(a, name):
    return next(r for r in a["resources"] if r["resource"].startswith(name))


def test_idle_with_eligible_work_is_named():
    a = idle_audit.audit(state(), queue({"id": "T-1"}), NOW)
    assert by(a, "GitHub")["state"] == "IDLE_WITH_ELIGIBLE_WORK"


def test_running_lease_is_running():
    a = idle_audit.audit(state(active={"task": "T-1", "lease": "ab"}), queue({"id": "T-1"}), NOW)
    assert by(a, "GitHub")["state"] == "RUNNING"


def test_old_lease_is_stale():
    a = idle_audit.audit(state(active={"task": "T-1", "lease": "ab", "claimed_at": "2026-12-03T00:00:00Z", "expires_at": "2026-12-03T03:00:00Z"}), queue({"id": "T-1"}), NOW)
    assert by(a, "GitHub")["state"] == "STALE_LEASE"


def test_dependency_and_backoff_and_locks_are_not_eligible():
    q = queue({"id": "T-1"}, {"id": "T-2", "depends_on": ["T-1"]}, {"id": "T-3"})
    s = state(tasks={"T-3": {"status": "locked", "not_before": "2026-12-06T00:00:00Z", "failure_class": "step_failed"}})
    a = idle_audit.audit(s, q, NOW)
    rows = {x["task"]: x for x in a["waiting"]["cpu"]["rows"]}
    assert rows["T-2"]["state"] == "WAITING_FOR_DEPENDENCY"
    assert rows["T-3"]["state"] == "STOPPED"
    assert rows["T-1"]["state"] == "IDLE_WITH_ELIGIBLE_WORK"


def test_gpu_lane_with_taken_slots_waits_for_gpu_and_unknown_stays_unknown():
    g = {"id": "G", "kind": "gpu_train"}
    s = state(resources={"kaggle": {"available": "busy"}, "github-actions": {"available": "yes"}, "colab": {}})
    assert by(idle_audit.audit(s, queue(g), NOW), "Kaggle")["state"] == "WAITING_FOR_GPU"
    s = state(resources={"kaggle": {}, "github-actions": {"available": "yes"}, "colab": {}})
    assert by(idle_audit.audit(s, queue(g), NOW), "Kaggle")["state"] == "UNKNOWN"
    assert by(idle_audit.audit(s, queue(g), NOW), "Colab")["state"] == "UNKNOWN"


def test_old_heartbeat_is_reported():
    a = idle_audit.audit(state(last_heartbeat="2026-12-05T09:00:00Z"), queue({"id": "T-1"}), NOW)
    assert a["heartbeat_state"] == "WAITING_FOR_HEARTBEAT" and a["heartbeat_age_min"] == 180.0


def test_the_controller_calls_itself_again_for_an_idle_lane():
    body = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "research-controller.yml").read_text(encoding="utf-8")
    assert "idle_audit.py --eligible" in body and "gh workflow run research-controller.yml" in body


def test_a_queued_research_kernel_is_queued_and_after_twenty_minutes_waits_for_the_provider():
    g = {"id": "G", "kind": "gpu_train"}
    cloud = {"kaggle": {"queued": ["theosmi/vyvy-research-abc"], "running": []}}
    s = state(active_gpu={"task": "G", "lease": "ab", "claimed_at": "2026-12-05T11:55:00Z", "expires_at": "2026-12-05T15:00:00Z"}, cloud=cloud)
    assert by(idle_audit.audit(s, queue(g), NOW), "Kaggle")["state"] == "QUEUED"
    s["active_gpu"]["claimed_at"] = "2026-12-05T11:00:00Z"
    assert by(idle_audit.audit(s, queue(g), NOW), "Kaggle")["state"] == "PROVIDER_QUEUE"


def test_the_tpu_lane_has_its_own_state():
    tpu = {"id": "TPU", "kind": "gpu_tpu"}
    s = state(resources={"kaggle": {"available": "busy"}, "github-actions": {"available": "yes"}, "colab": {}},
              cloud={"kaggle": {"quota": {"tpu": {"used_min": 0.0, "total_min": 1200.0}}}})
    assert by(idle_audit.audit(s, queue(tpu), NOW), "Kaggle TPU")["state"] == "IDLE_WITH_ELIGIBLE_WORK"
    s["cloud"]["kaggle"]["quota"]["tpu"]["used_min"] = 1200.0
    assert by(idle_audit.audit(s, queue(tpu), NOW), "Kaggle TPU")["state"] == "WAITING_FOR_QUOTA"
    s["cloud"] = {}
    assert by(idle_audit.audit(s, queue(tpu), NOW), "Kaggle TPU")["state"] == "UNKNOWN"


def test_a_handed_over_kernel_is_named_by_its_provider_state_and_a_complete_one_waits_for_its_artifact():
    base = {"last_heartbeat": "2026-12-05T11:50:00Z", "tasks": {}, "resources": {"kaggle": {"available": "yes", "free_min": 500}},
            "active_gpu": {"task": "T-9", "lease": "a" * 12, "claimed_at": "2026-12-05T11:00:00Z", "expires_at": "2026-12-05T15:00:00Z", "kernel": {"slug": "vyvy-research-x", "state": "QUEUED"}}}
    q = {"tasks": [{"id": "T-9", "kind": "gpu_train", "priority": 0}]}
    gpu = lambda st: [r for r in idle_audit.audit(st, q, NOW)["resources"] if r["resource"].startswith("Kaggle GPU")][0]  # noqa: E731
    assert gpu(base)["state"] == "PROVIDER_QUEUE"
    base["active_gpu"]["kernel"]["state"] = "COMPLETE"
    assert gpu(base)["state"] == "WAITING_FOR_ARTIFACT"
    base["active_gpu"]["kernel"]["state"] = "RUNNING"
    assert gpu(base)["state"] == "RUNNING"


def test_a_handed_over_kernel_keeps_its_lease_past_the_worker_limit():
    st = {"last_heartbeat": "2026-12-05T11:50:00Z", "tasks": {}, "resources": {"kaggle": {"available": "yes", "free_min": 500}},
          "active_gpu": {"task": "T-9", "lease": "a" * 12, "claimed_at": "2026-12-05T01:00:00Z", "expires_at": "2026-12-05T03:50:00Z",
                         "kernel": {"slug": "vyvy-research-x", "state": "QUEUED"}}}
    q = {"tasks": [{"id": "T-9", "kind": "gpu_train", "priority": 0}]}
    gpu = [r for r in idle_audit.audit(st, q, NOW)["resources"] if r["resource"].startswith("Kaggle GPU")][0]
    assert gpu["state"] == "PROVIDER_QUEUE"
    del st["active_gpu"]["kernel"]
    gpu = [r for r in idle_audit.audit(st, q, NOW)["resources"] if r["resource"].startswith("Kaggle GPU")][0]
    assert gpu["state"] == "STALE_LEASE"
