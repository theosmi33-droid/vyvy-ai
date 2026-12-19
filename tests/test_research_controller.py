"""The research controller: selection, lease, failure, interruption, quota, duplicates, stop, champion."""

import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import research_controller as rc  # noqa: E402

T0 = dt.datetime(2026, 12, 4, 12, 0, tzinfo=dt.timezone.utc)
MODELS = {"ok": {"licence": {"status": "verified_commercial_ok"}}, "new": {"licence": {"status": "unverified"}},
          "restricted": {"licence": {"status": "verified_restricted"}}}
CONTROL = {"stop": False, "pause_cpu": False, "pause_gpu": False, "loop_gpu_reserve_min": 700}


def task(tid, pr=4, kind="cpu_bench", **kw):
    t = {"id": tid, "exp": "EXP-102", "priority": pr, "kind": kind, "models": ["ok"], "max_attempts": 2, "max_minutes": 60,
         "params": {"label": tid.lower(), "repo": "a/b", "files": ["m.gguf"]}}
    t.update(kw)
    return t


def result(label, run, acc=0.5, n=245, sha="d1", size=100.0, peak=1.0, at="2026-12-04T10:00:00Z"):
    return {"experiment": "EXP-102", "label": label, "workflow_run": str(run), "measured_at": at, "data_sha256": sha, "size_mb": size,
            "machine": {"cpu_model": "x"}, "decision": {"measured": True, "accuracy": acc, "n": n, "intent_correct": round(acc * n), "peak_gb": peak}}


def step(queue, state=None, *, now=T0, control=None, quota=None, runs=None, results=None, busy=False, loop_open=True):
    state = state or rc.new_state()
    runs = runs or {}
    return rc.plan(now=now, control=control or CONTROL, state=state, queue={"tasks": queue}, models=MODELS, quota=quota,
                   run_of=lambda lease: runs.get(lease), results=results or {}, gpu_busy=busy, loop_open=loop_open)


def lease_of(state):
    return state["active"]["lease"]


def test_the_first_step_claims_the_highest_priority_task_before_anything_is_dispatched():
    st, act, _ = step([task("T-101-b", 4), task("T-100-a", 1)])
    assert act["do"] == "dispatch" and act["task"] == "T-100-a"
    assert st["active"]["task"] == "T-100-a" and st["tasks"]["T-100-a"]["status"] == "active"
    assert act["inputs"]["lease"] == lease_of(st) and st["next_task"] == "T-101-b"


def test_a_second_controller_sees_the_lease_and_starts_nothing_twice():
    st, act, _ = step([task("T-100-a")])
    st2, act2, log = step([task("T-100-a")], st, now=T0 + dt.timedelta(minutes=1), runs={lease_of(st): {"id": 7, "status": "in_progress", "conclusion": None}})
    assert act2["do"] == "wait" and st2["active"]["lease"] == lease_of(st)
    # the claim is old but its run is not visible yet: still no second start
    st3, act3, _ = step([task("T-100-a")], st, now=T0 + dt.timedelta(minutes=5))
    assert act3["do"] == "wait"


def test_a_finished_run_with_a_result_completes_the_task_and_the_next_one_starts_at_once():
    q = [task("T-100-a", 1), task("T-101-b", 2)]
    st, _, _ = step(q)
    runs = {lease_of(st): {"id": 7, "status": "completed", "conclusion": "success"}}
    st2, act, log = step(q, st, now=T0 + dt.timedelta(minutes=30), runs=runs, results={"r.json": result("x", 7)})
    assert st2["tasks"]["T-100-a"]["status"] == "completed" and st2["last_benchmark"]["run"] == "7"
    assert act["do"] == "dispatch" and act["task"] == "T-101-b"
    assert st2["champion"]["label"] == "x" and st2["champion"]["is_product_release"] is False


def test_a_failed_task_is_retried_then_locked_and_the_queue_goes_on():
    q = [task("T-100-a", 1), task("T-101-b", 2)]
    st, _, _ = step(q)
    runs = {lease_of(st): {"id": 7, "status": "completed", "conclusion": "failure"}}
    st, act, _ = step(q, st, now=T0 + dt.timedelta(minutes=10), runs=runs)
    assert st["tasks"]["T-100-a"]["status"] == "retry" and st["tasks"]["T-100-a"]["attempts"] == 1
    assert act["task"] == "T-101-b"  # the failed one waits for its back-off, the queue is not blocked
    # the other task finishes, the failed one is due again and fails the second time: locked, dev task recorded
    runs = {lease_of(st): {"id": 8, "status": "completed", "conclusion": "success"}}
    st, act, _ = step(q, st, now=T0 + dt.timedelta(minutes=40), runs=runs, results={"r": result("b", 8)})
    assert act["task"] == "T-100-a"
    runs = {lease_of(st): {"id": 9, "status": "completed", "conclusion": "failure"}}
    st, act, _ = step(q, st, now=T0 + dt.timedelta(minutes=80), runs=runs)
    assert st["tasks"]["T-100-a"]["status"] == "locked" and st["dev_tasks"] and act["do"] == "idle"
    assert st["last_error"]["task"] == "T-100-a" and st["retries_total"] == 2


def test_a_success_without_a_result_counts_as_a_failure():
    st, _, _ = step([task("T-100-a")])
    st, _, _ = step([task("T-100-a")], st, now=T0 + dt.timedelta(minutes=10), runs={lease_of(st): {"id": 7, "status": "completed", "conclusion": "success"}})
    assert st["tasks"]["T-100-a"]["last_error"].endswith("wrote no result")


def test_an_interrupted_run_leaves_a_restart_point_and_the_task_runs_again():
    st, _, _ = step([task("T-100-a")])
    runs = {lease_of(st): {"id": 7, "status": "completed", "conclusion": "cancelled"}}
    st, act, _ = step([task("T-100-a")], st, now=T0 + dt.timedelta(minutes=2), runs=runs)
    assert st["resume"]["reason"].startswith("interrupted") and st["tasks"]["T-100-a"]["status"] == "retry"
    st, act, _ = step([task("T-100-a")], st, now=T0 + dt.timedelta(minutes=30))
    assert act["do"] == "dispatch" and act["inputs"]["lease"] == lease_of(st) and st["active"]["attempt"] == 2


def test_a_claim_that_never_became_a_run_is_released_without_charging_an_attempt():
    st, _, _ = step([task("T-100-a")])
    st, act, _ = step([task("T-100-a")], st, now=T0 + dt.timedelta(minutes=rc.CLAIM_GRACE_MIN + 1))
    assert st["tasks"]["T-100-a"]["attempts"] == 0 and act["do"] == "dispatch"


def test_no_gpu_quota_switches_to_cpu_tasks_and_the_quota_comes_back():
    q = [task("T-100-g", 1, kind="gpu_selftest", est_gpu_minutes=100, worker_ready=True), task("T-101-c", 4)]
    quota = {"used": 1780, "total": 1800}
    st, act, _ = step(q, quota=quota)
    assert act["task"] == "T-101-c" and "min free" in st["tasks"]["T-100-g"]["reason"]
    st, act, _ = step(q, quota={"used": 0, "total": 1800})
    assert act["task"] == "T-100-g" and st["gpu"]["reserved"] == 100


def test_the_loop_keeps_its_share_of_the_week_while_it_may_start_a_round_and_gives_it_up_when_held():
    q = [task("T-100-g", 1, kind="gpu_selftest", est_gpu_minutes=300, worker_ready=True), task("T-101-c", 4)]
    quota = {"used": 1000, "total": 1800}  # 800 left, the loop keeps 700
    assert step(q, quota=quota, loop_open=True)[1]["task"] == "T-101-c"
    assert step(q, quota=quota, loop_open=False)[1]["task"] == "T-100-g"


def test_an_unknown_quota_or_a_busy_kernel_never_starts_a_gpu_task():
    q = [task("T-100-g", 1, kind="gpu_selftest", est_gpu_minutes=10, worker_ready=True), task("T-101-c", 4)]
    assert step(q, quota=None)[1]["task"] == "T-101-c"
    assert step(q, quota={"used": 0, "total": 1800}, busy=True)[1]["task"] == "T-101-c"
    assert step(q, quota={"used": 0, "total": 1800}, control=dict(CONTROL, pause_gpu=True))[1]["task"] == "T-101-c"


def test_a_gpu_task_without_a_worker_is_recorded_as_blocked_and_never_started():
    st, act, _ = step([task("T-100-g", 1, kind="gpu_train", est_gpu_minutes=10)], quota={"used": 0, "total": 1800})
    assert act["do"] == "idle" and st["tasks"]["T-100-g"]["status"] == "blocked"


def test_the_stop_switch_starts_nothing_new_but_still_collects_the_finished_run():
    q = [task("T-100-a", 1), task("T-101-b", 2)]
    st, _, _ = step(q)
    runs = {lease_of(st): {"id": 7, "status": "completed", "conclusion": "success"}}
    st, act, _ = step(q, st, now=T0 + dt.timedelta(minutes=5), control=dict(CONTROL, stop=True), runs=runs, results={"r": result("x", 7)})
    assert act["do"] == "stopped" and st["mode"] == "stopped" and st["tasks"]["T-100-a"]["status"] == "completed" and not st["active"]
    st, act, _ = step(q, st, now=T0 + dt.timedelta(minutes=6), control=dict(CONTROL, stop=True))
    assert act["do"] == "stopped"
    st, act, _ = step(q, st, now=T0 + dt.timedelta(minutes=7))  # switch released: it goes on
    assert act["task"] == "T-101-b"


def test_a_model_without_a_verified_licence_blocks_its_task_but_not_the_others():
    q = [task("T-100-a", 1, models=["new"]), task("T-101-b", 2, models=["restricted"]), task("T-102-c", 3)]
    st, act, _ = step(q)
    assert act["task"] == "T-102-c"
    assert st["tasks"]["T-100-a"]["status"] == "blocked" and "licence" in st["tasks"]["T-100-a"]["reason"]
    assert st["tasks"]["T-101-b"]["status"] == "blocked"  # restricted needs a human decision, never an automatic start


def test_dependencies_and_disabled_tasks_wait():
    q = [task("T-100-a", 1, disabled="proven"), task("T-101-b", 2, depends_on=["T-102-c"]), task("T-102-c", 3)]
    assert step(q)[1]["task"] == "T-102-c"


def test_champion_is_replaced_only_by_a_clear_advantage_on_the_same_data_and_the_old_one_stays_in_history():
    st = rc.new_state()
    seen = []

    def fold(r):  # the controller always folds ALL results, never just the new one
        seen.append(rc.entry(r))
        rc.update_champion(st, list(seen))

    fold(result("a", 1, acc=0.50))
    fold(result("b", 2, acc=0.52))  # within noise
    assert st["champion"]["label"] == "a"
    fold(result("c", 3, acc=0.62))
    assert st["champion"]["label"] == "c" and st["history"][-1]["old"]["label"] == "a"
    fold(result("d", 4, acc=0.99, sha="other", at="2026-12-04T09:00:00Z"))  # an older data version never takes over
    assert st["champion"]["label"] == "c"
    rc.update_champion(st, list(seen))
    assert len(st["history"]) == 1  # folding again changes nothing


def test_pareto_front_never_compares_different_data_versions():
    a, b, c = (rc.entry(result("a", 1, acc=0.6, size=900)), rc.entry(result("b", 2, acc=0.5, size=500)), rc.entry(result("c", 3, acc=0.4, size=900)))
    assert {e["label"] for e in rc.pareto([a, b, c])} == {"a", "b"}
    d = rc.entry(result("d", 4, acc=0.1, size=2000, sha="other"))
    assert "d" in {e["label"] for e in rc.pareto([a, b, c, d])}


def test_the_heartbeat_alone_does_not_make_a_commit_until_it_is_old():
    st, _, _ = step([])
    st["last_heartbeat_commit"] = rc.iso(T0)
    later, _, _ = step([], st, now=T0 + dt.timedelta(hours=3))
    assert not rc.commit_needed(st, later, T0 + dt.timedelta(hours=3))
    assert rc.commit_needed(st, later, T0 + dt.timedelta(hours=7))


def test_the_state_survives_a_round_trip_through_json():
    st, act, _ = step([task("T-100-a")])
    again = json.loads(json.dumps(st))
    assert again == st and rc.new_state().keys() <= st.keys()


def test_the_real_queue_is_consistent():
    queue = json.loads((ROOT / "research" / "queue.json").read_text(encoding="utf-8"))
    ids = [t["id"] for t in queue["tasks"]]
    assert len(ids) == len(set(ids))
    experiments = {e["id"] for e in json.loads((ROOT / "research" / "catalog" / "experiments.json").read_text(encoding="utf-8"))["experiments"]}
    models = {m["id"] for m in json.loads((ROOT / "research" / "catalog" / "models.json").read_text(encoding="utf-8"))["models"]}
    for t in queue["tasks"]:
        assert t["exp"] in experiments and 0 <= t["priority"] <= 6 and set(t.get("models", [])) <= models
        assert all(d in ids for d in t.get("depends_on", []))
        assert t["kind"] in ("cpu_bench", "cpu_tool", "cpu_selftest", "gpu_selftest", "gpu_train", "cpu_model", "gpu_tpu")
        if t["kind"] == "cpu_model":
            # a step on trained weights names the GPU task whose kernel output it reads, and waits for exactly that task
            assert t["params"]["tool"] in ("model-import", "model-export", "model-ablate", "model-lowbit", "model-base")
            if t["params"]["tool"] != "model-base":
                src = t["params"]["source"].removesuffix("-lane2")  # a second lane of a two-GPU kernel is the result of its first lane's task
                assert src in ids and src in t["depends_on"]
            else:
                assert t["params"]["base"] and "source" not in t["params"]
        assert rc.worker_inputs(t, "0" * 12)["task"] == t["id"]
        if t["kind"] == "cpu_bench":
            # a tokenizer measurement reads tokenizer.json of its repository, every other bench reads GGUF files
            want = ".json" if t["params"].get("tool") == "vocab-prune" else ".gguf"
            assert t["params"]["files"] and all(f.endswith(want) for f in t["params"]["files"])


def test_the_worker_checks_the_lease_and_the_controller_dispatches_only_after_the_commit():
    worker = (ROOT / ".github" / "workflows" / "research-worker.yml").read_text(encoding="utf-8")
    ctrl = (ROOT / ".github" / "workflows" / "research-controller.yml").read_text(encoding="utf-8")
    assert "research_controller.py verify" in worker and "steps.lease.outputs.held == 'true'" in worker
    assert "gh workflow run research-controller.yml" in worker  # a push by GITHUB_TOKEN would not start it
    assert "steps.commit.outputs.pushed == 'true'" in ctrl and ctrl.index("Commit the state") < ctrl.index("Dispatch the worker")
    assert "group: research-controller" in ctrl and "group: research-worker" in worker


def gpu_task(tid="T-200-g", **kw):
    t = task(tid, 2, kind="gpu_train", est_gpu_minutes=100, worker_ready=True, providers=["kaggle"], needs={"vram_gb": 14},
             params={"label": "x", "base": "a/b", "variant": "rslora", "budget": 60})
    t.update(kw)
    return t


def test_a_gpu_training_waits_for_complete_training_data_and_the_queue_goes_on():
    q = [gpu_task(), task("T-201-c", 4)]
    quota = {"used": 0, "total": 1800}
    st, act, _ = rc.plan(now=T0, control=CONTROL, state=rc.new_state(), queue={"tasks": q}, models=MODELS, quota=quota, run_of=lambda l: None,
                         results={}, gpu_busy=False, loop_open=False, data_ready=(False, "short: tasks_search 0"))
    assert act["task"] == "T-201-c" and "training data not ready" in st["tasks"]["T-200-g"]["reason"]
    st, act, _ = rc.plan(now=T0, control=CONTROL, state=rc.new_state(), queue={"tasks": q}, models=MODELS, quota=quota, run_of=lambda l: None,
                         results={}, gpu_busy=False, loop_open=False, data_ready=(True, "ok"))
    assert act["task"] == "T-200-g" and act["workflow"] == "research-gpu.yml" and act["inputs"]["variant"] == "rslora"
    assert st["resources"]["kaggle"]["available"] == "yes"


def test_a_task_that_may_use_colab_gets_a_prepared_notebook_not_a_dispatch_when_kaggle_cannot_take_it():
    q = [gpu_task(providers=["kaggle", "colab"]), task("T-201-c", 4)]
    st, act, _ = rc.plan(now=T0, control=CONTROL, state=rc.new_state(), queue={"tasks": q}, models=MODELS, quota={"used": 1790, "total": 1800},
                         run_of=lambda l: None, results={}, gpu_busy=False, loop_open=True)
    assert act["task"] == "T-201-c" and st["notebooks"] == ["T-200-g"] and st["resources"]["colab"]["available"] == "unknown"
    assert st["resources"]["colab"]["free_min"] is None  # an unknown Colab quota is never turned into hours


def test_a_gpu_task_that_needs_more_memory_than_the_t4_never_starts():
    q = [gpu_task(needs={"vram_gb": 40}), task("T-201-c", 4)]
    st, act, _ = step(q, quota={"used": 0, "total": 1800})
    assert act["task"] == "T-201-c" and "VRAM" in st["tasks"]["T-200-g"]["reason"]


def test_the_resource_table_names_what_is_prohibited_on_colab_free_and_keeps_colab_out_of_unattended_research():
    import cloud_resources as cr

    assert cr.PROVIDERS["colab"]["unattended"] == "unverified" and cr.PROVIDERS["colab"]["prohibited_free_tier"]
    snap = cr.snapshot(None, True)
    assert snap["kaggle"]["free_min"] is None and snap["colab"]["free_min"] is None
    assert cr.choose(gpu_task(providers=["colab"]), snap)[1] == "notebook"
    assert cr.choose(gpu_task(providers=["kaggle"]), snap)[0] is None


def test_runtime_track_reaches_the_worker_and_the_queue_has_a_next_twin() -> None:
    import json
    from pathlib import Path

    q = json.loads((Path(__file__).resolve().parents[1] / "research" / "queue.json").read_text(encoding="utf-8"))
    by = {t["id"]: t for t in q["tasks"]}
    twin = by["T-103-ministral-3b-next"]
    assert rc.worker_inputs(twin, "a" * 12)["runtime"] == "next"
    assert rc.worker_inputs(by["T-101-ministral-3b"], "a" * 12)["runtime"] == "pinned"
    assert twin["params"]["files"] == by["T-101-ministral-3b"]["params"]["files"]
    assert twin["params"]["label"] != by["T-101-ministral-3b"]["params"]["label"]


def test_a_runner_shutdown_is_an_infrastructure_failure_that_costs_no_attempt_and_only_twice():
    q = [task("T-100-a")]
    st, _, _ = step(q)
    now = T0
    for n in (1, 2):
        now += dt.timedelta(minutes=30)
        runs = {lease_of(st): {"id": 70 + n, "status": "completed", "conclusion": "failure",
                               "diagnosis": {"failed_step": None, "annotations": ["The runner has received a shutdown signal."]}}}
        st, act, _ = step(q, st, now=now, runs=runs)
        tst = st["tasks"]["T-100-a"]
        assert tst["failure_class"] == "infrastructure" and tst["attempts"] == 0 and tst["free_retries"] == n and tst["status"] == "retry"
        now += dt.timedelta(minutes=30)
        st, act, _ = step(q, st, now=now)
        assert act["do"] == "dispatch"
    now += dt.timedelta(minutes=30)
    runs = {lease_of(st): {"id": 79, "status": "completed", "conclusion": "failure",
                           "diagnosis": {"annotations": ["The runner has received a shutdown signal."]}}}
    st, _, _ = step(q, st, now=now, runs=runs)
    assert st["tasks"]["T-100-a"]["attempts"] == 1  # the free retries are used up: the third one is charged


def test_a_kernel_that_waits_in_the_providers_queue_costs_no_attempt_and_is_adopted_by_the_next_run():
    q = [gpu_task("T-200-g")]
    def gpu_step(state, now, runs=None):
        return rc.plan(now=now, control=CONTROL, state=state, queue={"tasks": q}, models=MODELS, quota={"used": 0, "total": 1800},
                       run_of=lambda lease: (runs or {}).get(lease), results={}, gpu_busy=False, loop_open=False, data_ready=(True, "ok"))

    st, _, _ = gpu_step(rc.new_state(), T0)
    now = T0
    for n in range(1, rc.PROVIDER_QUEUE_CYCLES + 1):
        now += dt.timedelta(minutes=250)
        runs = {st["active_gpu"]["lease"]: {"id": 80 + n, "status": "completed", "conclusion": "failure",
                               "diagnosis": {"failed_step": "Wait for the kernel", "annotations": ["provider_queue: u/vyvy-research-x still queued after 240 min"]}}}
        st, act, _ = gpu_step(st, now, runs)
        tst = st["tasks"]["T-200-g"]
        assert tst["failure_class"] == "provider_queue" and tst["attempts"] == 0 and tst["queue_cycles"] == n and tst["provider_queue"] is True
        assert act["do"] == "dispatch" and act["task"] == "T-200-g"  # the same task goes out again at once: the worker adopts the kernel
    now += dt.timedelta(minutes=250)
    runs = {st["active_gpu"]["lease"]: {"id": 99, "status": "completed", "conclusion": "failure",
                           "diagnosis": {"annotations": ["provider_queue: still queued"]}}}
    st, _, _ = gpu_step(st, now, runs)
    assert st["tasks"]["T-200-g"]["attempts"] == 1  # cycles used up: now it is charged


def test_the_loops_reserve_is_not_kept_against_the_own_pilots_the_owner_put_first():
    q = [gpu_task("T-301-p", params={"label": "x", "base": "a/b", "variant": "lora", "budget": 60})]
    ctl = dict(CONTROL, own_pilots_first=True, own_pilot_tasks=["T-301-p"])

    def go(control, free):
        return rc.plan(now=T0, control=control, state=rc.new_state(), queue={"tasks": q}, models=MODELS, quota={"used": 1800 - free, "total": 1800}, run_of=lambda lease: None,
                       results={}, gpu_busy=False, loop_open=True, data_ready=(True, "ok"))

    # 750 minutes free, the loop's reserve is 700 and CAN still be used (a round fits): without the owner's order it is kept, 50 usable minutes do not pay 100
    st, act, _ = go(dict(CONTROL), 750)
    assert act["do"] != "dispatch"
    # with the owner's order the reserve is not kept against the pilot
    st, act, log = go(ctl, 750)
    assert act["do"] == "dispatch" and act["task"] == "T-301-p" and any("reserve" in line for line in log)
    # 561 minutes free: the reserve of 700 cannot be used by the loop any more, so it keeps nothing, with or without the order (07.12.2026: 150 free, reserve 700, "0 free")
    for control in (dict(CONTROL), ctl):
        st, act, _ = go(control, 561)
        assert act["do"] == "dispatch" and act["task"] == "T-301-p"
    st, act, _ = go(ctl, 99)  # 99 minutes do not pay a pilot of 100
    assert act["do"] != "dispatch"


def test_a_lock_is_lifted_only_by_a_fix_made_after_the_failure():
    t = gpu_task("T-200-g")
    failed_at = T0
    tst = {"status": "locked", "attempts": 2, "not_before": (failed_at + dt.timedelta(hours=rc.LOCK_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ"), "failure_class": "step_failed"}
    assert rc.lift_lock(t, tst) is False  # no fix recorded
    t["fixed_at"] = (failed_at - dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert rc.lift_lock(t, tst) is False and tst["status"] == "locked"  # the fix is older than the failure: a new cause
    t["fixed_at"] = (failed_at + dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t["fixed_note"] = "OOM in the validation fixed"
    assert rc.lift_lock(t, tst) is True and tst["status"] == "pending" and tst["attempts"] == 0 and tst["not_before"] is None


def test_a_queued_kernel_of_a_parked_task_is_not_counted_against_that_task():
    import hashlib

    slug = "vyvy-research-" + hashlib.sha256(b"T-200-g").hexdigest()[:10]
    state = {"tasks": {"T-200-g": {"provider_queue": True}, "T-201-h": {}}}
    other = "u/vyvy-research-" + hashlib.sha256(b"T-201-h").hexdigest()[:10]
    assert rc.parked_kernels(state, [f"u/{slug}", other, "u/vyvy-train-x"]) == [f"u/{slug}"]
    # a task whose worker ended on the old step failure (status retry) owns its queued kernel just the same; a leased task's kernel is held by the live worker
    old_state = {"tasks": {"T-200-g": {"status": "retry"}}, "active_gpu": None}
    assert rc.parked_kernels(old_state, [f"u/{slug}"]) == [f"u/{slug}"]
    assert rc.parked_kernels({"tasks": {"T-200-g": {"status": "retry"}}, "active_gpu": {"task": "T-200-g"}}, [f"u/{slug}"]) == []


def test_the_gpu_worker_adopts_a_queued_kernel_of_its_task():
    wf = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "research-gpu.yml").read_text(encoding="utf-8")
    assert "id: adopt" in wf and "steps.adopt.outputs.adopt != 'true'" in wf
    assert wf.count("steps.adopt.outputs.adopt != 'true'") == 2  # the gates and the push are skipped for an adopted kernel


def test_a_failed_run_that_wrote_its_result_is_a_measured_negative_and_is_not_repeated():
    q = [task("T-100-a"), task("T-101-b", 5)]
    st, _, _ = step(q)
    runs = {lease_of(st): {"id": 7, "status": "completed", "conclusion": "failure"}}
    st, act, _ = step(q, st, now=T0 + dt.timedelta(minutes=10), runs=runs, results={"r.json": result("x", 7)})
    tst = st["tasks"]["T-100-a"]
    assert tst["failure_class"] == "measured_negative" and tst["status"] == "locked" and tst["attempts"] == 1
    assert st["dev_tasks"][-1]["need"].startswith("read the negative result") and st["last_error"]["class"] == "measured_negative"
    assert act["task"] == "T-101-b"


def test_the_failed_step_and_a_timeout_are_named_in_the_error():
    st, _, _ = step([task("T-100-a")])
    runs = {lease_of(st): {"id": 7, "status": "completed", "conclusion": "failure", "diagnosis": {"failed_step": "Build llama.cpp", "annotations": []}}}
    st, _, _ = step([task("T-100-a")], st, now=T0 + dt.timedelta(minutes=10), runs=runs)
    assert st["tasks"]["T-100-a"]["failure_class"] == "step_failed" and "Build llama.cpp" in st["tasks"]["T-100-a"]["last_error"]
    assert rc.classify_failure({"conclusion": "cancelled", "diagnosis": {"annotations": ["The job running on runner X has exceeded the maximum execution time of 120 minutes."]}}, [])[0] == "timeout"
    assert rc.classify_failure({"conclusion": "failure"}, [])[0] == "unknown"


def test_the_controller_workflow_dispatches_the_workflow_the_plan_names():
    """04.12.2026: T-205 was refused with HTTP 422 because every dispatch went to research-worker.yml, whatever kind of task the plan held."""
    text = (ROOT / ".github" / "workflows" / "research-controller.yml").read_text(encoding="utf-8")
    assert "gh workflow run research-worker.yml" not in text and "['action'].get('workflow'" in text
    st, act, _ = step([task("T-200-a", 1, kind="gpu_train", worker_ready=True, providers=["kaggle"], est_gpu_minutes=60,
                            params={"label": "a", "base": "b"})], quota={"total": 1800, "used": 0, "refresh": None})
    assert act["do"] == "dispatch" and act["workflow"] == "research-gpu.yml"
    assert step([task("T-100-b", 1)])[1]["workflow"] == "research-worker.yml"


def model_task(tid="T-340-import", source="T-200-g", **kw):
    t = task(tid, 1, kind="cpu_model", depends_on=[source], params={"label": "import", "tool": "model-import", "source": source, "quant": ["q8_0", "q4_k_m"]})
    t.update(kw)
    return t


def test_a_step_on_trained_weights_waits_for_its_training_and_then_goes_to_the_model_worker():
    q = [gpu_task(), model_task(), task("T-201-c", 4)]
    quota = {"used": 0, "total": 1800}
    # the training is not done: the import waits, the queue goes on
    st, act, _ = step(q, quota=quota, loop_open=False)
    assert act["task"] == "T-200-g" or act["task"] == "T-201-c"
    assert "waits for T-200-g" in st["tasks"]["T-340-import"]["reason"]
    # the training is done: the import is next (priority 1) and runs in research-model.yml with the source and the tool
    done = rc.new_state()
    rc.task_state(done, "T-200-g")["status"] = "completed"
    st, act, _ = step([gpu_task(), model_task(), task("T-201-c", 4)], state=done, quota=quota, loop_open=False)
    assert act["task"] == "T-340-import" and act["workflow"] == "research-model.yml"
    assert act["inputs"]["tool"] == "model-import" and act["inputs"]["source"] == "T-200-g" and act["inputs"]["quant"] == "q8_0,q4_k_m"


def test_the_model_worker_checks_the_lease_keeps_numbers_only_and_tells_the_controller():
    wf = (ROOT / ".github" / "workflows" / "research-model.yml").read_text(encoding="utf-8")
    ctrl = (ROOT / ".github" / "workflows" / "research-controller.yml").read_text(encoding="utf-8")
    assert "research_controller.py verify" in wf and "steps.lease.outputs.held == 'true'" in wf and "environment: kaggle" in wf
    assert "gh workflow run research-controller.yml" in wf and "group: research-model" in wf
    assert "research-(worker|gpu|model|tpu)" in ctrl
    uploaded = wf.split("upload-artifact")[1].split("retention-days")[0]
    assert "research_import.py" in wf and "research_export.py" in wf
    assert not any(w in uploaded for w in ("models", "keep", "kout", ".gguf", "safetensors"))  # weights and model files are never uploaded or committed
    assert "git add research/results research/predictions" in wf and "git add models" not in wf


def test_a_cpu_task_and_a_gpu_task_hold_a_lease_each_and_neither_waits_for_the_other():
    q = [task("T-100-c", 1), gpu_task("T-200-g")]
    quota = {"used": 0, "total": 1800}
    st, act, _ = step(q, quota=quota, loop_open=False)
    assert act["task"] == "T-100-c" and st["active"]["task"] == "T-100-c" and not st["active_gpu"]
    # the CPU task runs for hours: the GPU task is still dispatched at once, to the GPU worker, with its own lease
    st2, act2, _ = step(q, state=st, quota=quota, loop_open=False, runs={st["active"]["lease"]: {"id": 1, "status": "in_progress", "conclusion": None}})
    assert act2["do"] == "dispatch" and act2["task"] == "T-200-g" and act2["workflow"] == "research-gpu.yml"
    assert st2["active"]["task"] == "T-100-c" and st2["active_gpu"]["task"] == "T-200-g" and st2["gpu"]["reserved"] == 100
    # both leases held: nothing new starts and the plan says wait
    st3, act3, _ = step(q + [task("T-101-d", 1)], state=st2, quota=quota, loop_open=False,
                        runs={st2["active"]["lease"]: {"id": 1, "status": "in_progress", "conclusion": None}, st2["active_gpu"]["lease"]: {"id": 2, "status": "in_progress", "conclusion": None}})
    assert act3["do"] == "wait"
    # the GPU lease ends, the CPU one goes on: the GPU lane is free again and its reservation is released
    st4, act4, _ = step(q, state=st3, quota=quota, loop_open=False,
                        runs={st3["active"]["lease"]: {"id": 1, "status": "in_progress", "conclusion": None}, st3["active_gpu"]["lease"]: {"id": 2, "status": "completed", "conclusion": "failure"}})
    assert st4["active"]["task"] == "T-100-c" and not st4["active_gpu"] and st4["gpu"]["reserved"] == 0


def test_the_worker_check_accepts_the_lease_of_either_lane():
    st = rc.new_state()
    st["active_gpu"] = {"task": "T-200-g", "lease": "a" * 12}
    st["active"] = {"task": "T-100-c", "lease": "c" * 12}
    assert rc.lease_check(st, "T-200-g", "a" * 12, False, {})[0] and rc.lease_check(st, "T-100-c", "c" * 12, False, {})[0]
    assert not rc.lease_check(st, "T-100-c", "a" * 12, False, {})[0]


def test_each_product_class_gets_its_own_champion_judged_only_against_its_own_models():
    q = {"tasks": [{"id": "T-1", "params": {"label": "p4", "product_class": "vyvy-4gb", "lane2": {"label": "p8", "product_class": "vyvy-8gb"}}},
                   {"id": "T-2", "params": {"label": "export-p4", "product_class": "vyvy-4gb"}}]}
    mk = lambda label, acc: {"label": label, "exp": "EXP-007", "run": "1", "measured_at": "t", "accuracy": acc, "n": 245, "correct": round(acc * 245), "size_mb": 900.0, "peak_gb": 2.0,  # noqa: E731
                             "data_sha256": "d", "cpu": "x", "runtime": "pinned", "llama_cpp_python": "1"}
    st = rc.new_state()
    rc.update_class_champions(st, [mk("export-p4-q8_0", 0.7), mk("export-p4-q4_k_m", 0.5), mk("p8", 0.9), mk("ministral-3b", 0.95)], q)
    assert st["champions"]["vyvy-4gb"]["label"] == "export-p4-q8_0" and st["champions"]["vyvy-8gb"]["label"] == "p8"  # a prefix matches the exports; the reference model is in neither class
    assert rc.class_of("ministral-3b", rc.label_classes(q)) is None
    assert "champions" in rc.new_state()


def handover_steps():
    q = [gpu_task("T-200-g")]

    def go(state, now, runs=None, ks=None, hand=None, results=None):
        return rc.plan(now=now, control=CONTROL, state=state, queue={"tasks": q}, models=MODELS, quota={"used": 0, "total": 1800}, run_of=lambda lease: (runs or {}).get(lease),
                       results=results or {}, gpu_busy=False, loop_open=False, data_ready=(True, "ok"), handovers=hand, kernel_state=(lambda slug: ks))

    st, act, _ = go(rc.new_state(), T0)
    return q, go, st, act


def test_a_worker_may_end_while_its_kernel_waits_the_controller_follows_the_kernel_and_sends_one_collect_worker():
    q, go, st, act = handover_steps()
    lease = st["active_gpu"]["lease"]
    hand = {"T-200-g": {"task": "T-200-g", "lease": lease, "kernel": "u/" + rc.kernel_slug("T-200-g"), "pushed_at": "2026-12-04T10:00:00Z"}}
    ended = {lease: {"id": 5, "status": "completed", "conclusion": "success"}}
    now = T0
    for state_name in ("QUEUED", "RUNNING", "QUEUED"):  # the worker ended; no result, no failure, no new dispatch, the lease stays
        now += dt.timedelta(minutes=15)
        st, act, _ = go(st, now, ended, state_name, hand)
        assert st["active_gpu"]["lease"] == lease and st["tasks"]["T-200-g"]["attempts"] == 0 and st["active_gpu"]["kernel"]["state"] == state_name
        assert act["do"] != "dispatch" or act["task"] != "T-200-g"
    now += dt.timedelta(minutes=15)
    st, act, _ = go(st, now, ended, None, hand)  # state not readable: still no verdict
    assert st["active_gpu"]["lease"] == lease and st["tasks"]["T-200-g"]["attempts"] == 0
    now += dt.timedelta(minutes=15)
    st, act, log = go(st, now, ended, "COMPLETE", hand)  # complete: exactly one collect dispatch with the same lease
    assert act["do"] == "dispatch" and act["task"] == "T-200-g" and act["lease"] == lease and act["inputs"]["collect"] == "true" and st["active_gpu"]["collects"] == 1
    now += dt.timedelta(minutes=15)
    st, act, _ = go(st, now, {lease: {"id": 6, "status": "in_progress", "conclusion": None}}, "COMPLETE", hand)  # the collect worker runs: wait for it
    assert st["active_gpu"]["lease"] == lease and not (act["do"] == "dispatch" and act["task"] == "T-200-g")
    now += dt.timedelta(minutes=15)
    st, act, _ = go(st, now, {lease: {"id": 6, "status": "completed", "conclusion": "success"}}, "COMPLETE", hand, {"r.json": result("x", 6)})
    assert st["tasks"]["T-200-g"]["status"] == "completed" and not st["active_gpu"]


def test_a_handed_over_kernel_that_failed_or_a_collect_that_found_nothing_is_a_charged_failure_and_a_foreign_record_is_ignored():
    q, go, st, act = handover_steps()
    lease = st["active_gpu"]["lease"]
    hand = {"T-200-g": {"task": "T-200-g", "lease": lease, "kernel": "u/k", "pushed_at": "2026-12-04T10:00:00Z"}}
    ended = {lease: {"id": 5, "status": "completed", "conclusion": "success"}}
    st2, _, _ = go(st, T0 + dt.timedelta(minutes=30), ended, "FAILED", hand)
    tst = st2["tasks"]["T-200-g"]
    assert tst["attempts"] == 1 and tst["failure_class"] == "step_failed" and "FAILED" in tst["last_error"]
    assert not (st2["active_gpu"] and st2["active_gpu"]["task"] == "T-200-g" and st2["active_gpu"]["lease"] == lease)  # the old lease is settled
    # a record of an older lease is not this lease's kernel: the worker that ended without a result is a plain failure
    foreign = {"T-200-g": dict(hand["T-200-g"], lease="aaaaaaaaaaaa")}
    st3, _, _ = go(st, T0 + dt.timedelta(minutes=30), ended, "RUNNING", foreign)
    assert st3["tasks"]["T-200-g"]["attempts"] == 1
    # collect already sent once and the kernel is COMPLETE but nothing was written: charged, no endless collect loop
    st4, act4, _ = go(st, T0 + dt.timedelta(minutes=30), ended, "COMPLETE", hand)
    assert act4["inputs"]["collect"] == "true"
    st5, act5, _ = go(st4, T0 + dt.timedelta(minutes=60), {lease: {"id": 6, "status": "completed", "conclusion": "success"}}, "COMPLETE", hand)
    assert st5["tasks"]["T-200-g"]["attempts"] == 1


def test_the_worker_hands_the_kernel_over_and_the_collect_beat_wakes_the_controller():
    root = Path(__file__).resolve().parents[1]
    wf = (root / ".github" / "workflows" / "research-gpu.yml").read_text(encoding="utf-8")
    assert "HANDOVER_MIN" in wf and "research/kernels/" in wf and "collect:" in wf and "steps.wait.outputs.handover != 'true'" in wf
    assert "240 * 60" not in wf  # no runner waits hours for the provider's queue any more
    coll = (root / ".github" / "workflows" / "collect.yml").read_text(encoding="utf-8")
    assert "has-handover" in coll and "research-controller.yml" in coll


def test_the_observed_kernel_transitions_are_kept_as_measurements_and_unknown_values_stay_unknown():
    import idle_audit

    q, go, st, act = handover_steps()
    lease = st["active_gpu"]["lease"]
    hand = {"T-200-g": {"task": "T-200-g", "lease": lease, "kernel": "u/k", "pushed_at": "2026-12-04T10:00:00Z"}}
    ended = {lease: {"id": 5, "status": "completed", "conclusion": "success"}}
    st, _, _ = go(st, T0 + dt.timedelta(minutes=15), ended, "QUEUED", hand)
    m = st["metrics"]["kernels"]["T-200-g"]
    assert m["first_queued_seen"] and "first_running_seen" not in m
    st, _, _ = go(st, T0 + dt.timedelta(minutes=45), ended, "RUNNING", hand)
    rep = idle_audit.audit(st, {"tasks": [{"id": "T-200-g", "kind": "gpu_train", "priority": 0}]}, T0 + dt.timedelta(minutes=50))
    row = rep["kernel_metrics"][0]
    assert row["task"] == "T-200-g" and row["provider_wait_min"] is not None and row["run_observed_min"] is None  # no COMPLETE seen yet: unknown, not zero
    assert "vermeidbare Leerlaufminuten" in rep["unmeasured"]


def test_a_handed_over_kernel_that_waits_gets_a_notebook_pinned_to_the_commit_of_the_kernel(tmp_path, monkeypatch):
    pinned, current = "b" * 40, "c" * 40
    monkeypatch.setattr(rc, "RESEARCH", tmp_path)
    monkeypatch.setattr(rc, "HANDOVERS", tmp_path / "kernels")
    (tmp_path / "kernels").mkdir()
    (tmp_path / "kernels" / "T-200-g.json").write_text(json.dumps({"task": "T-200-g", "lease": "a" * 12, "commit": pinned}))
    other = gpu_task("T-201-h")
    state = {"active_gpu": {"task": "T-200-g", "lease": "a" * 12, "kernel": {"slug": "vyvy-research-x", "state": "QUEUED"}}, "notebooks": ["T-201-h"]}
    rc.write_notebooks(state, {"tasks": [gpu_task(), other]}, current)
    assert state["notebooks"] == ["T-200-g", "T-201-h"]
    assert pinned in (tmp_path / "notebooks" / "T-200-g.ipynb").read_text() and current not in (tmp_path / "notebooks" / "T-200-g.ipynb").read_text()
    assert current in (tmp_path / "notebooks" / "T-201-h.ipynb").read_text()


def test_the_restart_block_names_leases_kernels_errors_and_derives_the_product_line(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "HANDOVERS", tmp_path)
    (tmp_path / "T-200-g.json").write_text(json.dumps({"task": "T-200-g", "lease": "a" * 12, "commit": "d" * 40, "pushed_at": "2026-12-06T13:05:17Z", "handed_over_by_run": "77"}))
    q = {"tasks": [gpu_task(acceptance="weights with sha256"), task("T-201-c", 4), task("T-202-d", 5, disabled=True, depends_on=["T-200-g"]), task("T-203-e", 6, depends_on=["T-200-g"])]}
    st = rc.new_state()
    st["active_gpu"] = {"task": "T-200-g", "lease": "a" * 12, "claimed_at": "2026-12-06T13:04:42Z", "kernel": {"slug": "vyvy-research-x", "state": "QUEUED", "checked_at": "t"}}
    rc.task_state(st, "T-200-g")["status"] = "active"
    rc.task_state(st, "T-202-d").update(status="locked", last_error="boom")
    rc.task_state(st, "T-203-e").update(status="pending", reason="waits for T-200-g")
    text = "\n".join(rc.restart_block(st, q, {"stop": False}))
    assert "vyvy-research-x state QUEUED" in text and "code commit " + "d" * 40 in text and "handed over by run 77" in text
    assert "Next three tasks that can start: T-201-c (P4)" in text and "T-203-e" not in text.split("Next three")[1].splitlines()[0]
    assert "boom" not in text  # a disabled task is no open error
    assert "Mission" not in text and "T-301" not in text and "Acceptance" not in text  # no typed mission or acceptance text: they go stale
    reg = json.loads((rc.ROOT / "core" / "model_registry.json").read_text(encoding="utf-8"))
    assert all(v["candidate"]["pack"] in text and v["fallback"]["pack"] in text for v in reg["classes"].values() if not v.get("planned"))  # the model line is derived from the registry
    assert "Release status (core/release_readiness_cloud_v1.json" in text and "stop = False" in text


def test_while_the_owner_stop_switch_is_set_the_restart_block_offers_no_next_tasks():
    q = {"tasks": [task("T-201-c", 4)]}
    text = "\n".join(rc.restart_block(rc.new_state(), q, {"stop": True}))
    assert "Next three tasks" not in text and "stop = True" in text and "nothing new starts" in text


def test_a_task_that_runs_on_colab_is_released_never_dispatched_again_and_completed_from_its_result():
    now = dt.datetime(2026, 12, 6, 20, 0, tzinfo=dt.timezone.utc)
    q = {"tasks": [gpu_task("T-200-g"), task("T-201-c", 4, depends_on=["T-200-g"])]}
    st = rc.new_state()
    st["active_gpu"] = {"task": "T-200-g", "lease": "a" * 12, "claimed_at": "2026-12-06T13:04:42Z", "expires_at": "2026-12-06T15:00:00Z", "run_id": None,
                        "kernel": {"slug": "vyvy-research-x", "state": "QUEUED"}}
    rc.task_state(st, "T-200-g")["status"] = "active"
    ext = {"T-200-g": {"provider": "colab", "started_at": "2026-12-06T19:50:00Z", "note": "Kaggle kernel cancelled", "result_run": "colab-1"}}
    log = rc.apply_external(st, q, {k: {**v, "result_run": None} for k, v in ext.items()}, {}, now)
    assert st["active_gpu"] is None and st["tasks"]["T-200-g"]["status"] == "external" and "colab" in st["tasks"]["T-200-g"]["reason"] and log
    assert rc.runnable(q["tasks"][0], st["tasks"]["T-200-g"], st, {}, MODELS, now, snap={}) and "colab" in rc.runnable(q["tasks"][0], st["tasks"]["T-200-g"], st, {}, MODELS, now, snap={})
    assert rc.runnable(q["tasks"][1], rc.task_state(st, "T-201-c"), st, {}, MODELS, now, snap={}) == "waits for T-200-g"
    res = {"r": {"experiment": "EXP-007", "label": "x", "workflow_run": "colab-1", "data_sha256": "d", "kind": "k", "measured_at": "2026-12-06T21:00:00Z"}}
    rc.apply_external(st, q, ext, res, now)
    assert st["tasks"]["T-200-g"]["status"] == "completed" and st["tasks"]["T-200-g"]["result"] == ["EXP-007_x_colab-1.json"]
    assert rc.runnable(q["tasks"][1], rc.task_state(st, "T-201-c"), st, {}, MODELS, now, snap={}) is None


def test_a_collect_worker_needs_the_handover_record_and_may_run_after_the_lease_was_released():
    """06.12.2026: the collect worker of a finished kernel was refused as 'duplicate dispatch' and T-206 and T-201 were charged a failure with their numbers lying at Kaggle."""
    st = rc.new_state()
    st["active_gpu"] = {"task": "T-200-g", "lease": "a" * 12}
    rec = {"T-200-g": {"task": "T-200-g", "lease": "a" * 12}}
    assert rc.lease_check(st, "T-200-g", "a" * 12, False, {})[0] is True
    assert rc.lease_check(st, "T-200-g", "b" * 12, False, rec)[0] is False  # a normal worker needs the lease in the state
    assert rc.lease_check(st, "T-200-g", "a" * 12, True, rec)[0] is True
    st["active_gpu"] = None  # the lease was released after the failed first collect
    assert rc.lease_check(st, "T-200-g", "a" * 12, False, rec)[0] is False
    assert rc.lease_check(st, "T-200-g", "a" * 12, True, rec)[0] is True
    assert rc.lease_check(st, "T-200-g", "a" * 12, True, {})[0] is False  # no record, no collect
    assert rc.lease_check(st, "T-200-g", "b" * 12, True, rec)[0] is False  # another lease
    wf = (ROOT / ".github" / "workflows" / "research-gpu.yml").read_text(encoding="utf-8")
    assert '$([ "$COLLECT" = true ] && echo --collect)' in wf


def test_a_task_no_longer_listed_as_external_returns_to_the_queue():
    q = {"tasks": [gpu_task("T-200-g")]}
    st = rc.new_state()
    rc.task_state(st, "T-200-g").update(status="external", reason="runs on colab")
    log = rc.apply_external(st, q, {}, {}, dt.datetime(2026, 12, 7, 8, 0, tzinfo=dt.timezone.utc))
    assert st["tasks"]["T-200-g"]["status"] == "pending" and log
    rc.apply_external(st, q, {"T-200-g": {"provider": "colab"}}, {}, dt.datetime(2026, 12, 7, 8, 0, tzinfo=dt.timezone.utc))
    assert st["tasks"]["T-200-g"]["status"] == "external"
