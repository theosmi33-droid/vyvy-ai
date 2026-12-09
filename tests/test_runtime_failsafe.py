"""Fail-safe operation against REAL processes (a stand-in server that hangs, crashes, fails to load), a real SQLite ledger killed in the middle of an action, a fake cgroup tree and the operating profiles.
No release rests on these alone: tests/test_runtime_failsafe.py covers the logic with real helper processes; the operating-system limits are exercised on the Linux runner by
.github/workflows/runtime-fault-injection.yml."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from vyvy_core import model_pack, operating_profile as op, os_guard
from vyvy_core.auth import Ledger, NotExecuted, SqliteLedgerStore
from vyvy_core.supervisor import CORE_ONLY, NORMAL, PROTECTION, ModelSpec, Policy, Reading, RefusedStart, Supervisor, http_health, popen_launcher, proc_reading

ROOT = Path(__file__).resolve().parent.parent
STUB = ROOT / "tests" / "fixtures" / "fake_llama_server.py"


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def spec(port, mode="ok", model_id="main", qualified=True, hardware_ok=True, extra=()):
    return ModelSpec(model_id, [sys.executable, str(STUB), "--port", str(port), "--mode", mode, *extra], qualified, hardware_ok)


def drive(sup: Supervisor, port: int, until, seconds: float = 25.0, step: float = 0.15) -> bool:
    """Run the watchdog against the real process until `until(sup)` holds or the time is up."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        h = sup._handle
        reading = proc_reading(h.pid, http_health(f"http://127.0.0.1:{port}", 0.4)) if h is not None and h.poll() is None else Reading()
        sup.tick(reading)
        if until(sup):
            return True
        time.sleep(step)
    return False


@pytest.fixture
def sups():
    made = []
    yield made
    for s in made:
        s.stop("Testende")


def make(sups, port, mode="ok", policy=None, fallback=None, **kw):
    s = Supervisor(spec(port, mode, **kw), popen_launcher, policy or Policy(start_timeout_s=8, stop_grace_s=2, recover_after_s=0.5), fallback)
    sups.append(s)
    return s


def test_a_healthy_model_becomes_normal_and_requests_are_admitted_only_then(sups):
    port = free_port()
    s = make(sups, port)
    assert s.admit()[0] is False  # nothing started yet: PROTECTION, with the reason
    s.start()
    assert drive(s, port, lambda x: x.state == NORMAL) and s.admit() == (True, "")


def test_never_two_models_at_once_and_the_fallback_is_started_only_after_main_is_gone_and_only_when_qualified(sups):
    p1, p2 = free_port(), free_port()
    s = make(sups, p1, fallback=spec(p2, "ok", "fallback", qualified=False))
    s.start()
    assert drive(s, p1, lambda x: x.state == NORMAL)
    with pytest.raises(RefusedStart, match="nie zwei"):
        s.start(spec(p2, "ok", "other"))
    pid_main = s._handle.pid
    assert s.use_fallback("Test") is False and s.alive() and s._handle.pid == pid_main  # unqualified fallback: refused, MAIN keeps running
    assert s.events[-1].kind == "fallback_refused"
    s.fallback = spec(p2, "ok", "fallback", qualified=True, hardware_ok=False)
    assert s.use_fallback("Hardware") is False and s.alive()
    s.fallback = spec(p2, "ok", "fallback", qualified=True, hardware_ok=True)
    main_handle = s._handle
    assert s.use_fallback("Test") is True
    assert main_handle.poll() is not None and s._handle.pid != pid_main  # the old process was gone before the new one existed
    assert drive(s, p2, lambda x: x.state == NORMAL) and s.current.model_id == "fallback"


def test_a_crash_is_restarted_within_the_budget_and_then_core_only_with_the_reason(sups):
    port = free_port()
    s = make(sups, port, "crash", Policy(start_timeout_s=8, stop_grace_s=2, max_restarts=2, restart_window_s=60, recover_after_s=0.2), extra=("--after", "0.8"))
    s.start()
    assert drive(s, port, lambda x: x.state == CORE_ONLY, seconds=40)
    kinds = [e.kind for e in s.events]
    assert kinds.count("crashed") >= 3 and "restart_budget" in kinds and "Code 139" in " ".join(e.reason for e in s.events)
    ok, why = s.admit()
    assert ok is False and "CORE_ONLY" in why
    assert s.tick(Reading(healthy=True)) == CORE_ONLY  # no further automatic attempt
    s.main = spec(port, "ok")
    s.reset()
    s.start()
    assert drive(s, port, lambda x: x.state == NORMAL)  # a person (or an update) may leave CORE_ONLY


def test_a_model_that_cannot_load_ends_in_core_only_and_a_hardware_mismatch_is_refused_at_once(sups):
    port = free_port()
    s = make(sups, port, "load-fail", Policy(start_timeout_s=5, stop_grace_s=1, max_restarts=1, recover_after_s=0.1))
    s.start()
    assert drive(s, port, lambda x: x.state == CORE_ONLY, seconds=20)
    t = make(sups, port, hardware_ok=False)
    with pytest.raises(RefusedStart):
        t.start()
    assert t.state == CORE_ONLY and "Hardwareanforderungen" in t.reason


def test_a_hung_process_is_stopped_after_three_failed_probes_and_comes_back(sups):
    port = free_port()
    marker = str(Path(tempfile.mkdtemp()) / "hung")
    s = make(sups, port, "hang-once", Policy(start_timeout_s=8, stop_grace_s=2, health_failures_to_stop=3, recover_after_s=0.2), extra=("--marker", marker))
    s.start()
    first = s._handle
    # the first process hangs, but it counts as loading until its start time-out: shorten it so the test does not wait
    s._loading = False
    assert drive(s, port, lambda x: x.state == NORMAL and x._handle is not first, seconds=40)
    assert first.poll() is not None and any(e.kind == "stopped" and "antwortet nicht" in e.reason for e in s.events)


def test_loading_that_never_finishes_is_stopped_at_the_time_limit(sups):
    port = free_port()
    s = make(sups, port, "never-ready", Policy(start_timeout_s=2, stop_grace_s=1, max_restarts=0, recover_after_s=0.1))
    s.start()
    assert drive(s, port, lambda x: x.state == CORE_ONLY, seconds=20)
    assert any("Laden dauerte länger" in e.reason for e in s.events)


def test_memory_over_the_limit_swap_and_pressure_stop_main_in_a_controlled_way_and_it_returns_only_after_clean_readings(sups):
    port = free_port()
    now = [100.0]
    s = Supervisor(spec(port), popen_launcher, Policy(start_timeout_s=8, stop_grace_s=2, rss_limit_mb=1000, pressure_some_avg10_limit=20.0, recover_after_s=30.0), clock=lambda: now[0])
    sups.append(s)
    s.start()
    assert drive(s, port, lambda x: x.state == NORMAL)
    first = s._handle
    assert s.tick(Reading(True, rss_mb=1500)) == PROTECTION and first.poll() is not None and "über der Grenze" in s.reason
    now[0] += 5
    assert s.tick(Reading(None, 100, 0, 5.0)) == PROTECTION and not s.alive()  # first clean reading only starts the count
    now[0] += 10
    assert s.tick(Reading(None, 100, 0, 50.0)) == PROTECTION and not s.alive()  # pressure again: the count starts over
    now[0] += 10
    s.tick(Reading(None, 100, 0, 1.0))
    now[0] += 31
    s.tick(Reading(None, 100, 0, 1.0))
    assert s.alive()  # 30 s clean: MAIN is started again
    assert drive(s, port, lambda x: x.state == NORMAL)
    assert s.tick(Reading(True, rss_mb=10, swap_mb=40)) == PROTECTION and "ausgelagert" in s.reason  # swap use of the model is never tolerated


def test_paging_of_the_model_from_the_ssd_is_recognised_by_the_read_rate_after_loading_and_not_by_loading_itself(sups):
    port = free_port()
    now = [0.0]
    s = Supervisor(spec(port), popen_launcher, Policy(start_timeout_s=8, stop_grace_s=2, ssd_read_mb_per_min_limit=100.0, recover_after_s=30.0), clock=lambda: now[0])
    sups.append(s)
    s.start()
    assert drive(s, port, lambda x: x.state == NORMAL)
    s._io_last = None
    assert s.tick(Reading(True, io_read_mb=2000)) == NORMAL  # the first sample is only the baseline (loading read the file)
    now[0] += 60
    assert s.tick(Reading(True, io_read_mb=2050)) == NORMAL  # 50 MB in a minute: normal
    now[0] += 60
    assert s.tick(Reading(True, io_read_mb=2400)) == PROTECTION and "von der SSD" in s.reason  # 350 MB in a minute: the model is paged in from the disk


def test_a_load_that_eats_more_memory_than_allowed_is_stopped_while_it_loads(sups):
    port = free_port()
    s = make(sups, port, "never-ready", Policy(start_timeout_s=60, stop_grace_s=2, rss_limit_mb=500, recover_after_s=30.0))
    s.start()
    first = s._handle
    assert s.tick(Reading(healthy=False, rss_mb=900)) == PROTECTION and "beim Laden" in s.reason and first.poll() is not None


def test_a_request_over_the_time_limit_is_reported_and_a_silent_server_is_stopped(sups):
    port = free_port()
    now = [0.0]
    s = Supervisor(spec(port), popen_launcher, Policy(start_timeout_s=8, stop_grace_s=2, request_timeout_s=10, recover_after_s=0.1), clock=lambda: now[0])
    sups.append(s)
    s.start()
    assert drive(s, port, lambda x: x.state == NORMAL)
    rid = s.begin_request()
    now[0] += 11
    assert s.overdue_requests() == [rid]
    s.tick(Reading(healthy=None))
    assert s.alive()  # unknown health is not proof of a hang
    s.tick(Reading(healthy=False))
    s.end_request(rid)
    assert s.overdue_requests() == []


def test_every_transition_is_an_event_with_time_from_to_and_reason(sups):
    port = free_port()
    seen = []
    s = Supervisor(spec(port), popen_launcher, Policy(start_timeout_s=8, stop_grace_s=2), sink=seen.append)
    sups.append(s)
    s.start()
    assert drive(s, port, lambda x: x.state == NORMAL)
    assert [e.kind for e in seen][:2] == ["starting", "ready"] and all(e.reason and e.from_state and e.to_state and e.at >= 0 for e in seen) and seen == s.events


# ----- an action interrupted in the middle of a write is never repeated unchecked ------------------------------------------------------------------------------------------------------------
CHILD = """
import os, sys
sys.path.insert(0, sys.argv[1])
from vyvy_core.auth import Ledger, SqliteLedgerStore
def run():
    open(sys.argv[3], "a").write("write\\n")   # the effect
    os._exit(9)                                  # the process dies before the outcome is stored
Ledger(store=SqliteLedgerStore(sys.argv[2])).execute_once("act-1", run, lambda: None)
"""


def test_an_action_interrupted_in_the_middle_is_not_repeated_after_the_restart(tmp_path):
    db, effects = tmp_path / "ledger.db", tmp_path / "effects.txt"
    subprocess.run([sys.executable, "-c", CHILD, str(ROOT), str(db), str(effects)], timeout=60)
    assert effects.read_text() == "write\n"
    runs = []
    led = Ledger(store=SqliteLedgerStore(db))
    assert "act-1" in led.unknown and "act-1" not in led.done  # found in flight: unknown
    out = led.execute_once("act-1", lambda: runs.append(1) or {"status": "done"}, lambda: None)
    assert out["status"] == "unknown" and runs == []  # never run again while the real state is unclear
    out = led.execute_once("act-1", lambda: runs.append(1) or {"status": "done"}, lambda: {"status": "done", "id": 7})
    assert out["recovered"] is True and runs == []  # the probe found it done: stored, not repeated
    assert Ledger(store=SqliteLedgerStore(db)).done["act-1"]["id"] == 7  # and survives the next restart


def test_an_unexpected_error_leaves_the_outcome_unknown_but_a_refusal_before_any_effect_does_not(tmp_path):
    led = Ledger(store=SqliteLedgerStore(tmp_path / "l.db"))
    with pytest.raises(RuntimeError):
        led.execute_once("a", lambda: (_ for _ in ()).throw(RuntimeError("boom")), lambda: None)
    assert "a" in led.unknown
    with pytest.raises(NotExecuted):
        led.execute_once("b", lambda: (_ for _ in ()).throw(NotExecuted("refused")), lambda: None)
    assert "b" not in led.unknown
    runs = []
    assert led.execute_once("b", lambda: runs.append(1) or {"status": "done"}, lambda: None)["status"] == "done" and runs == [1]  # a sure non-execution may be tried again


# ----- the operating system: what is there, what is missing, what is written (only with consent) ----------------------------------------------------------------------------------------
def fake_cgroup(tmp_path, delegated=True, writable=True):
    root = tmp_path / "cg"
    own = root / "user.slice" / "svc"
    own.mkdir(parents=True)
    (root / "cgroup.controllers").write_text("cpu memory io")
    (own / "cgroup.subtree_control").write_text("memory" if delegated else "")
    (own / "memory.pressure").write_text("some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n")
    proc = tmp_path / "self_cgroup"
    proc.write_text("0::/user.slice/svc\n")
    if not writable:
        own.chmod(0o555)
    return root, proc, own


def test_the_probe_names_what_is_missing_and_nothing_is_written_without_consent(tmp_path):
    root, proc, own = fake_cgroup(tmp_path, delegated=False)
    pr = os_guard.probe(root, proc, "Linux")
    assert pr.cgroup_v2 and not pr.memory_controller_for_children and not pr.can_confine and any("nicht an Untergruppen delegiert" in p for p in pr.problems)
    before = sorted(str(p) for p in root.rglob("*"))
    out = os_guard.apply(pr, "vyvy-test", os_guard.plan_limits(4000), 4242, consent=False, root=root)
    assert out["applied"] is False and "keine Freigabe" in out["reason"] and sorted(str(p) for p in root.rglob("*")) == before
    assert os_guard.apply(pr, "vyvy-test", os_guard.plan_limits(4000), 4242, consent=True, root=root)["applied"] is False  # prerequisites missing: still nothing written
    assert (own / "cgroup.subtree_control").read_text() == ""  # the parent's delegation is never touched
    assert os_guard.probe(tmp_path / "nothing", proc, "Linux").problems[0].startswith("cgroup v2 nicht eingehängt")
    assert "nicht" in os_guard.probe(tmp_path, proc, "Windows").problems[0] and os_guard.windows_status()["verified"] is False


def test_with_consent_and_delegation_one_child_group_gets_exactly_the_four_values(tmp_path):
    root, proc, own = fake_cgroup(tmp_path)
    pr = os_guard.probe(root, proc, "Linux")
    assert pr.can_confine
    limits = os_guard.plan_limits(4000)
    assert limits == {"memory.max": str(4000 * 1024 * 1024), "memory.high": str(int(4000 * 1024 * 1024 * 0.9)), "memory.swap.max": "0"}
    out = os_guard.apply(pr, "vyvy-ai", limits, 4242, consent=True, root=root)
    g = Path(out["group"])
    assert out["applied"] and g.parent == own and (g / "memory.max").read_text() == limits["memory.max"] and (g / "memory.swap.max").read_text() == "0" and (g / "cgroup.procs").read_text() == "4242"
    with pytest.raises(ValueError):
        os_guard.apply(pr, "../etc", limits, 1, consent=True, root=root)
    (g / "memory.pressure").write_text("some avg10=12.50 avg60=3.00 avg300=1.00 total=99\nfull avg10=4.00 avg60=0.00 avg300=0.00 total=5\n")
    (g / "memory.events").write_text("low 0\nhigh 3\nmax 1\noom 1\noom_kill 1\n")
    snap = os_guard.snapshot(g)
    assert snap["pressure"]["some_avg10"] == 12.5 and snap["events"]["oom_kill"] == 1 and snap["events"]["high"] == 3


def test_a_group_without_write_permission_is_recognised(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root darf überall schreiben")
    root, proc, own = fake_cgroup(tmp_path, writable=False)
    try:
        pr = os_guard.probe(root, proc, "Linux")
        assert not pr.writable and any("Schreibrechte" in p for p in pr.problems) and not pr.can_confine
    finally:
        own.chmod(0o755)


# ----- operating profiles: complete, consistent with the packs, tuning only inside the qualified values, no silent change -----------------------------------------------------------------
PACKS = model_pack.load()
DOC = op.load()


def test_the_operating_profiles_are_complete_consistent_with_the_packs_and_none_is_released():
    assert op.validate(DOC, PACKS) == []
    assert {p["role"] for p in DOC["profiles"]} == {"main", "fallback"} and all(p["status"] != "freigegeben" and p["acceptance"] is None for p in DOC["profiles"])
    for cls in ("edge-4gb", "professional-8gb"):
        assert [p["role"] for p in DOC["profiles"] if p["class"] == cls].count("main") == 1  # one MAIN per class
    prof_e4b = next(p for p in DOC["profiles"] if p["id"].startswith("professional-8gb/main"))
    assert prof_e4b["context"]["qualified_tokens"] == 4096 and "8192" in prof_e4b["context"]["note"]  # the class target is not qualified: said openly


def test_a_profile_cannot_be_released_without_acceptance_context_and_measured_linux_compatibility():
    import copy

    d = copy.deepcopy(DOC)
    p = next(x for x in d["profiles"] if x["id"].startswith("professional-8gb/main"))
    p["status"] = "freigegeben"
    msgs = " ".join(op.validate(d, PACKS))
    assert "ohne Kennung der unabhängigen Abnahme" in msgs and "UNBELEGT" in msgs and "Kontext der Klasse" in msgs
    p["model"]["sha256"] = "zz"
    p["runtime"]["commit"] = "HEAD"
    p["chat_template"]["kwargs"] = {"enable_thinking": True}
    p["runtime"]["fixed_flags"] = ["--cache-ram 8192"]
    msgs = " ".join(op.validate(d, PACKS))
    assert "prüfsumme" in msgs and "Laufzeit-Commit" in msgs and "Vorlagenparameter" in msgs and "abstimmbare Werte" in msgs and "--slot-save-path" in msgs


def test_autotuning_stays_inside_the_qualified_values_and_a_silent_change_is_refused():
    p = DOC["profiles"][0]
    t = op.autotune(p, 6, 12)
    assert t["threads"] in p["tuning"]["threads"]["qualified"] and t["ubatch"] in p["tuning"]["ubatch"]["qualified"]
    assert "weniger Kerne" in op.autotune(p, 2, 4)["note"] and op.autotune(p, 6, 12)["note"] == ""
    argv = op.compose_argv(p, t, "llama-server", "/data/q40-ple-q3.gguf")
    assert argv[argv.index("--host") + 1] == "127.0.0.1" and op.unchanged(p, argv, "/data/q40-ple-q3.gguf") == []
    with pytest.raises(ValueError):
        op.compose_argv(p, {"threads": 7, "ubatch": 32}, "llama-server", "/m/x.gguf")  # not a qualified value
    for change in (["-c", "8192"], ["--cache-ram", "8192"], ["-ctk", "q4_0"], ["--temp", "1.2"]):
        diff = op.unchanged(p, argv + change, "/data/q40-ple-q3.gguf")
        assert diff, change
        with pytest.raises(ValueError, match="stille Änderung"):
            op.assert_unchanged(p, argv + change, "/data/q40-ple-q3.gguf")
    other = [a if a != "/data/q40-ple-q3.gguf" else "/data/other.gguf" for a in argv]  # another model file under the same profile
    assert op.unchanged(p, other, "/data/q40-ple-q3.gguf")
    tuned = list(argv)
    tuned[tuned.index("-t") + 1] = "2"
    assert op.unchanged(p, tuned, "/data/q40-ple-q3.gguf") == []  # the tunable value itself is free (inside the qualified set, checked by compose_argv)


# ----- local resource check at installation (no model suite) ---------------------------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(not hasattr(os, "nice"), reason="nur POSIX")
def test_the_model_process_runs_with_a_lower_priority_than_the_office_applications():
    h = popen_launcher([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        time.sleep(0.5)
        base = os.getpriority(os.PRIO_PROCESS, 0)
        assert os.getpriority(os.PRIO_PROCESS, h.pid) == min(base + 5, 19)
    finally:
        h.kill()
        h.wait()


def test_the_health_probe_asks_only_the_local_server():
    assert http_health("http://192.0.2.1:8080", 0.2) is False and http_health("http://example.com", 0.2) is False  # never another address: no connection is even tried


def test_the_installation_check_reads_llama_bench_names_every_problem_with_numbers_and_runs_no_model_suite():
    from vyvy_core import hardware, install_check as ic

    classes = hardware.load_profiles()
    p = next(x for x in DOC["profiles"] if x["id"].startswith("edge-4gb/main"))
    out = '[{"n_prompt": 512, "n_gen": 0, "avg_ts": 103.2}, {"n_prompt": 0, "n_gen": 128, "avg_ts": 16.7}]'
    bench = ic.parse_bench(out)
    assert bench == {"prefill_tps": 103.2, "decode_tps": 16.7} and ic.parse_bench("kein JSON") == {} and ic.parse_bench("{}") == {}
    argv = ic.bench_argv(p, "llama-bench", "/m/x.gguf", 4)
    assert argv[:3] == ["llama-bench", "-m", "/m/x.gguf"] and argv[argv.index("-o") + 1] == "json" and argv[argv.index("-ub") + 1] == "32"
    ok_host = hardware.Host(8 * 10**9 + 589_934_592, "Intel i5-8500", 6, 6, ("avx2", "fma"), None, None, "Linux 6.8")
    nc = os_guard.Probe("Linux", True, "/", True, True, True, True)
    good = ic.check(p, ok_host, classes["edge-4gb"], nc, 50 * 10**9, {"prefill_tps": 110.0, "decode_tps": 35.0}, p["model"]["bytes"])
    assert good["ok"] is True and good["model_suite_run"] is False and not good["problems"]
    slow = ic.check(p, ok_host, classes["edge-4gb"], nc, 50 * 10**9, bench, p["model"]["bytes"])
    assert slow["ok"] is False and "unter der Untergrenze" in " ".join(slow["problems"]) and "16.7" in " ".join(slow["problems"])
    weak = hardware.Host(4 * 10**9, "alter Rechner", 1, 2, (), None, None, "Linux 5")
    bad = ic.check(p, weak, classes["edge-4gb"], os_guard.Probe("Linux", problems=["cgroup v2 nicht eingehängt"]), 1 * 10**9, None, p["model"]["bytes"])
    msgs = " ".join(bad["problems"])
    assert not bad["ok"] and "Arbeitsspeicher" in msgs and "AVX2" in msgs and "Plattenplatz" in msgs and "physischer Kern" in msgs
    assert any("Geschwindigkeit nicht gemessen" in n for n in bad["notes"]) and any("cgroup v2 nicht eingehängt" in n for n in bad["notes"])
