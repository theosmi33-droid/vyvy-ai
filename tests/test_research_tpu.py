"""TPU-Bahn: eigene Bahn und eigenes Kontingent, der Smoke-Test sagt, was nicht lief, der Job schreibt nur Zahlen."""

import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import research_controller as rc  # noqa: E402
import research_tpu_job as job  # noqa: E402

SHA = "a" * 40


def task():
    return next(t for t in json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))["tasks"] if t["id"] == "T-390-tpu-smoke")


def test_the_tpu_task_has_its_own_lane_workflow_and_no_gpu_reservation():
    t = task()
    assert rc.lane_of(t) == "active_tpu" and rc.workflow_of(t) == "research-tpu.yml"
    state = rc.new_state()
    state["gpu"] = {"reserved": 0}
    rc.claim(state, t, dt.datetime(2026, 12, 5, tzinfo=dt.timezone.utc))
    assert state["active_tpu"]["task"] == t["id"] and state["gpu"]["reserved"] == 0 and state["active_gpu"] is None
    assert set(rc.worker_inputs(t, "0" * 12)) == {"task", "lease", "exp", "label", "budget", "attempt"}


def test_a_gpu_lease_does_not_hold_the_tpu_lane():
    t = task()
    busy = {"active_gpu"}
    pick, _ = rc.select({"tasks": [t]}, {"tasks": {}}, {}, {}, dt.datetime(2026, 12, 5, tzinfo=dt.timezone.utc),
                        snap={"kaggle": {"vram_gb": 15, "free_min": None, "available": "busy"}, "colab": {"vram_gb": 15, "free_min": None, "available": "unknown"}}, busy_lanes=busy)
    assert pick is not None and pick["id"] == t["id"]


def test_the_kernel_is_a_tpu_kernel_with_a_tpu_slug(tmp_path):
    kid = job.write_kaggle(tmp_path, "theosmi", "o/r", SHA, "T-390-tpu-smoke")
    meta = json.loads((tmp_path / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert kid.startswith("theosmi/vyvy-research-tpu-") and meta["enable_tpu"] and not meta["enable_gpu"] and meta["machine_shape"] == "TpuV5E8"
    assert "research/tpu/tpu_smoke.py" in (tmp_path / "train.py").read_text(encoding="utf-8")


def test_job_refuses_bad_input(tmp_path):
    for bad in (("theosmi", "o/r", "abc", "T-390-x"), ("theosmi", "o/r", SHA, "T-39-x"), ("the osmi", "o/r", SHA, "T-390-x")):
        try:
            job.write_kaggle(tmp_path, *bad)
        except SystemExit:
            continue
        raise AssertionError(bad)


def test_the_result_holds_numbers_only_and_names_what_did_not_run():
    m = {"ran_on_tpu": False, "jax": None, "unavailable": {"jax": "ImportError: no module"}}
    d = job.result_from_manifest(m, exp="EXP-140", label="tpu-smoke", task="T-390-tpu-smoke", run="1", now="x", kernel="k", minutes=3.0, commit=SHA)
    assert d["decision"] is None and d["speed"] is None and d["tpu_run"]["ran_on_tpu"] is False and "jax" in d["tpu_run"]["unavailable"]
    assert "no claim that MicroMoE trains on TPU" in d["kind"]


def test_the_tpu_workflow_checks_lease_and_quota_and_does_not_count_queue_time_as_run_time():
    wf = (ROOT / ".github" / "workflows" / "research-tpu.yml").read_text(encoding="utf-8")
    assert "research_controller.py verify" in wf and "steps.lease.outputs.held == 'true'" in wf and "environment: kaggle" in wf
    assert "kaggle_quotas" in wf and "--accelerator TpuV5E8" in wf and "queue_max" in wf and "run_start" in wf
    assert "gh workflow run research-controller.yml" in wf and "group: research-tpu" in wf


def test_the_smoke_test_reports_unavailable_parts(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "research" / "tpu"))
    import tpu_smoke

    monkeypatch.setattr(tpu_smoke, "jax_part", lambda out: (_ for _ in ()).throw(ImportError("no jax here")))
    monkeypatch.setattr(tpu_smoke, "torch_xla_part", lambda out: out.update(torch_xla={"device": "xla:0"}))
    monkeypatch.setattr(sys, "argv", ["x", "--out", str(tmp_path)])
    assert tpu_smoke.main() == 0
    m = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert m["ran_on_tpu"] is False and "jax" in m["unavailable"] and m["torch_xla"]["device"] == "xla:0"


def test_colab_notebooks_carry_the_micromoe_trainer_and_the_second_lane(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "RESEARCH", tmp_path)
    queue = json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))
    rc.write_notebooks({"notebooks": ["T-301-micromoe-upcycling"]}, queue, SHA)
    names = sorted(p.name for p in (tmp_path / "notebooks").iterdir())
    assert names == ["T-301-micromoe-upcycling-lane2.ipynb", "T-301-micromoe-upcycling.ipynb"]
    body = (tmp_path / "notebooks" / "T-301-micromoe-upcycling.ipynb").read_text(encoding="utf-8")
    assert "upcycle_moe.py" in body and "delta" in body
    assert "full" in (tmp_path / "notebooks" / "T-301-micromoe-upcycling-lane2.ipynb").read_text(encoding="utf-8")
