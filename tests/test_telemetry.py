"""P0-003: telemetry per request and per task family, from the server's own measurement; nothing is estimated."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import office_eval as oe  # noqa: E402
import serve_and_run as sr  # noqa: E402
from vyvy_core import telemetry as tel  # noqa: E402
from vyvy_core.auth import Identity, Ledger, Policy  # noqa: E402
from vyvy_core.data import FixtureData  # noqa: E402
from vyvy_core.llm import Completion  # noqa: E402
from vyvy_core.router import ROUTE_FIELDS, Assistant  # noqa: E402

ANNA = Identity("anna", "t1", frozenset({"buero"}))
GRANTS = {"buero": {"calendar.read", "tasks.read", "mail.read"}}


class Timed:
    """A chat that reports the server's own timings per call, like llama-server."""

    def complete(self, messages, *, schema=None, max_tokens=300):
        if schema is not None and "tool" in json.dumps(schema)[:300]:
            return Completion(json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "tasks_overdue"}), 12, 400, 0.9, {"prompt_n": 100, "prompt_ms": 400.0, "cache_n": 300, "predicted_n": 12, "predicted_ms": 480.0})
        return Completion("x", 5, 50, 0.4, {"prompt_n": 50, "prompt_ms": 200.0, "cache_n": 0, "predicted_n": 5, "predicted_ms": 150.0})


def test_a_request_reports_where_its_time_went():
    d = FixtureData()
    d.task_rows = [{"id": "k1", "tenant": "t1", "user": "anna", "title": "Alt", "due": "2026-11-01", "done": False}]
    a = Assistant(Timed(), d, Policy({k: set(v) for k, v in GRANTS.items()}, d.owner_of), Ledger(), today=lambda: __import__("datetime").date(2026, 12, 8))
    ans = a.ask(ANNA, "Was ist bei mir überfällig, bitte genau auflisten?", {})
    t = ans.telemetry
    assert ans.status == "answered" and t["total_s"] >= 0 and "route" in t["spans"] and "tool" in t["spans"]
    routed = [c for c in t["calls"] if c["role"] == "router"]
    n = len(routed)
    assert n >= 1 and routed[0]["prompt_n"] == 100 and routed[0]["cache_n"] == 300 and abs(routed[0]["overhead_s"] - 0.02) < 1e-6 and routed[0]["ttft_s"] > 0.4
    assert t["prefill"] == {"tokens": 100 * n, "seconds": round(0.4 * n, 3)} and t["generation"] == {"tokens": 12 * n, "seconds": round(0.48 * n, 3)}
    assert t["cache_hit_rate"] == 0.75 and t["engine_s"] >= 0.0 and abs(t["model_s"] - 0.9 * n) < 1e-6


def test_generation_throughput_is_not_end_to_end_throughput():
    s = {"total_s": 10.0, "generation": {"tokens": 50, "seconds": 5.0}, "prefill": {"tokens": 200, "seconds": 8.0}}
    r = tel.speed([s])
    assert r == {"generation_tps": 10.0, "prefill_tps": 25.0, "end_to_end_tps": 5.0}


def test_the_recorder_sums_spans_and_names_the_overhead_of_a_waiting_call():
    r = tel.Recorder()
    with r.span("tool"):
        pass
    r.call("writer", 5.0, {"prompt_n": 10, "prompt_ms": 1000.0, "predicted_n": 10, "predicted_ms": 2000.0, "cache_n": 0})
    s = r.summary(pids=[])
    assert s["calls"][0]["overhead_s"] == 2.0 and s["rss_mb"] is None and "tool" in s["spans"]  # 5 s wall, 3 s of the server's own work: 2 s waited


def test_the_family_report_names_the_dominant_consumer():
    def turn(router, writer, tool):
        return {"ok": True, "telemetry": {"total_s": router + writer + tool + 0.1, "spans": {"tool": tool, "check": 0.0}, "calls": [{"role": "router", "wall_s": router, "overhead_s": 0.0}, {"role": "writer", "wall_s": writer, "overhead_s": 0.2}],
                                          "prefill": {"tokens": 100, "seconds": 2.0}, "generation": {"tokens": 20, "seconds": 2.0}, "cache_hit_rate": 0.5, "rss_mb": 3200.0}}

    doc = {"H01-001": [{"ok": True, "turns": [turn(1.0, 0.0, 0.01)]}], "H05-001": [{"ok": True, "turns": [turn(1.0, 9.0, 0.01)]}]}
    r = oe.telemetry_by_family(doc)
    assert r["available"] and r["per_family"]["H01"]["dominant"] == "router_model_s" and r["per_family"]["H05"]["dominant"] == "writer_model_s" and r["per_family"]["H05"]["rss_mb_max"] == 3200.0
    assert oe.telemetry_by_family({"A-1": [{"ok": True, "turns": [{"ok": True}]}]})["available"] is False  # an old run says so


def test_the_server_counters_become_deltas_and_throughputs():
    before = {"prompt_tokens_total": 100.0, "prompt_seconds_total": 4.0, "tokens_predicted_total": 50.0, "tokens_predicted_seconds_total": 5.0, "n_tokens_max": 800.0}
    after = {"prompt_tokens_total": 600.0, "prompt_seconds_total": 24.0, "tokens_predicted_total": 250.0, "tokens_predicted_seconds_total": 25.0, "n_tokens_max": 1900.0, "requests_deferred": 0.0}
    r = sr.metrics_report(before, after)
    assert r["prompt_tokens_total"] == 500 and r["generation_tps_server"] == 10.0 and r["prefill_tps_server"] == 25.0 and r["n_tokens_max"] == 1900.0


def test_the_prometheus_text_of_the_fork_is_read(tmp_path, monkeypatch):
    text = "# TYPE llamacpp:prompt_tokens_total counter\nllamacpp:prompt_tokens_total 1234\nllamacpp:predicted_tokens_seconds 9.5\nllamacpp:tokens_predicted_total 77\nllamacpp:requests_deferred 0\nllamacpp:spec_decode_num_accepted_tokens_per_pos_total{position=\"0\"} 3\n"

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return text.encode()

    monkeypatch.setattr(sr.urllib.request, "urlopen", lambda *a, **k: R())
    assert sr.scrape_metrics(1) == {"prompt_tokens_total": 1234.0, "tokens_predicted_total": 77.0, "requests_deferred": 0.0}
