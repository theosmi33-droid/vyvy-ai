"""Orchestrator, cost guard, quota ledger and result import of the free-compute infrastructure (tools/free_compute, tools/benchmark). Fake providers only: nothing starts, nothing leaves the machine."""

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.benchmark import schema  # noqa: E402
from tools.free_compute import cost_guard, result_importer  # noqa: E402
from tools.free_compute.orchestrator import Orchestrator, job_key  # noqa: E402
from tools.free_compute.providers.base import NotAutomatable, Provider  # noqa: E402
from tools.free_compute.providers.github import GitHubProvider  # noqa: E402
from tools.free_compute.quota_manager import Ledger  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)
FREE = {"name": "x", "billing_required": False, "credit_card_required": False, "verified_on": "2026-12-09", "status": "verfuegbar"}
REGISTRY = {"github-actions": {**FREE, "name": "github-actions"}, "kaggle": {**FREE, "name": "kaggle"}, "blacksmith": {**FREE, "name": "blacksmith", "billing_required": True}}
LIMITS = {"github-actions": {"max_concurrent": 5, "minutes_per_period": None, "period_days": 7}, "kaggle": {"max_concurrent": 1, "minutes_per_period": 100, "period_days": 7}}


def record(**kw) -> dict:
    rec = {"schema_version": 1, "experiment_id": "x", "git_commit": "abc", "runtime_commit": "def", "model_name": "gemma-4-e2b", "model_sha256": "a" * 64, "quantisation": "q40-ple-q3", "provider": "github-actions",
           "runner_type": "ubuntu-24.04-arm", "cpu_model": "Neoverse-N2", "architecture": "arm64", "threads": 4, "variant": "base", "decode_tokens_per_s": 21.0, "cost_eur": 0.0, "measured_at": "2026-12-09T10:00:00Z"}
    rec.update(kw)
    return rec


class Fake(Provider):
    def __init__(self, name, states, ok=True):
        super().__init__(run=lambda argv: (0, ""))
        self.name, self.states, self.ok, self.submitted = name, list(states), ok, []

    def can_run(self, job):
        return (self.ok, "ok" if self.ok else "nein")

    def submit(self, job):
        self.submitted.append(job["id"])
        return f"r{len(self.submitted)}"

    def status(self, remote_id):
        return self.states.pop(0) if self.states else "running"

    def fetch(self, remote_id, dest):
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "summary.json").write_text(json.dumps([schema.validate(record())]), encoding="utf-8")
        return [dest / "summary.json"]


def make(tmp_path, providers, limits=None):
    return Orchestrator(tmp_path / "orch", REGISTRY, providers, Ledger(None, limits or LIMITS), clock=lambda: NOW)


def test_the_cost_guard_accepts_only_free_standard_runners_and_free_providers():
    for ok in ("ubuntu-24.04", "ubuntu-24.04-arm", "ubuntu-slim", "windows-11-arm", "macos-26", "macos-26-intel"):
        assert cost_guard.check_runner_label(ok) == ok
    for bad in ("ubuntu-latest-8-cores", "ubuntu-24.04-16core", "gpu-t4-4-core", "group: big", "self-hosted", "macos-26-xlarge", "windows-2025-large", "ubuntu-99.04", ""):
        with pytest.raises(cost_guard.CostRefused):
            cost_guard.check_runner_label(bad)
    with pytest.raises(cost_guard.CostRefused):
        cost_guard.check_job({"provider": "blacksmith"}, REGISTRY)
    with pytest.raises(cost_guard.CostRefused):
        cost_guard.check_job({"provider": "github-actions", "runner": "ubuntu-24.04", "cost_eur": 0.01}, REGISTRY)
    with pytest.raises(cost_guard.CostRefused):
        cost_guard.check_job({"provider": "unbekannt"}, REGISTRY)
    with pytest.raises(cost_guard.CostRefused):
        cost_guard.check_provider({**FREE, "verified_on": None})


def test_the_quota_ledger_limits_concurrency_and_the_period_budget_and_never_invents_a_provider():
    led = Ledger(None, {"kaggle": {"max_concurrent": 1, "minutes_per_period": 100, "period_days": 7}})
    assert led.can_start("kaggle", 60, NOW)[0]
    led.start("a", "kaggle", 60, NOW)
    assert "gleichzeitige" in led.can_start("kaggle", 10, NOW)[1]
    led.finish("a", NOW + dt.timedelta(minutes=50))
    assert led.can_start("kaggle", 40, NOW + dt.timedelta(minutes=60))[0]  # 50 used + 40 = 90 <= 100
    assert "ausgeschöpft" in led.can_start("kaggle", 60, NOW + dt.timedelta(minutes=60))[1]
    assert led.can_start("kaggle", 60, NOW + dt.timedelta(days=8))[0]  # a new period
    assert not led.can_start("colab", 1, NOW)[0]  # no limits in the registry: not released


def test_a_job_runs_once_dependencies_wait_and_the_result_is_imported_once(tmp_path):
    fake = Fake("github-actions", ["succeeded", "succeeded"])
    o = make(tmp_path, {"github-actions": fake})
    spec = {"name": "bench-arm", "kind": "benchmark", "workflow": "x.yml", "params": {"a": "1"}, "expected_minutes": 10}
    a = o.enqueue(spec)
    assert o.enqueue(dict(spec)) == a  # identical job: no second run
    b = o.enqueue({"name": "compare", "kind": "benchmark", "workflow": "y.yml", "params": {}, "depends_on": [a], "needs": {"providers": ["github-actions"]}})
    store = tmp_path / "store"
    assert o.step(store)["started"] == 1 and o.jobs[b]["state"] == "queued"  # b waits for a
    o.step(store)
    assert o.jobs[a]["state"] == "succeeded" and len(o.jobs[a]["imported"]) == 1
    o.step(store)
    o.step(store)
    assert o.jobs[b]["state"] == "succeeded" and fake.submitted == [a, b]
    assert len(list((store / "summary").glob("*.json"))) == 1  # the same experiment content: stored once
    events = [json.loads(line)["event"] for line in (tmp_path / "orch" / "events.jsonl").read_text().splitlines()]
    assert "deduplicated" in events and events.count("started") == 2


def test_a_failed_job_is_retried_only_up_to_the_limit_and_a_refused_provider_never_starts(tmp_path):
    fake = Fake("github-actions", ["failed", "failed"])
    o = make(tmp_path, {"github-actions": fake})
    j = o.enqueue({"name": "x", "kind": "benchmark", "workflow": "x.yml", "max_attempts": 2})
    for _ in range(6):
        o.step(tmp_path / "s")
    assert o.jobs[j]["state"] == "failed" and o.jobs[j]["attempts"] == 2 and len(fake.submitted) == 2
    paid = Fake("blacksmith", [])
    o.providers["blacksmith"] = paid
    k = o.enqueue({"name": "paid", "kind": "benchmark", "needs": {"providers": ["blacksmith"]}})
    o.step(tmp_path / "s")
    assert o.jobs[k]["state"] == "queued" and "Billing" in o.jobs[k]["error"] and paid.submitted == []


def test_an_interrupted_run_is_resumed_from_the_state_file(tmp_path):
    o = make(tmp_path, {"github-actions": Fake("github-actions", [])})
    j = o.enqueue({"name": "x", "kind": "benchmark", "workflow": "x.yml"})
    o.step(tmp_path / "s")
    assert o.jobs[j]["state"] == "running"
    o2 = make(tmp_path, {"github-actions": Fake("github-actions", ["succeeded"])})  # a new process reads the same state
    assert o2.jobs[j]["state"] == "running" and o2.jobs[j]["remote_id"] == "r1"
    o2.step(tmp_path / "s")
    assert o2.jobs[j]["state"] == "succeeded"


def test_a_manual_provider_never_blocks_the_queue(tmp_path):
    class Manual(Fake):
        manual = True

        def submit(self, job):
            raise NotAutomatable("manuell: Notebook öffnen")

    reg = {**REGISTRY, "colab": {**FREE, "name": "colab"}}
    limits = {**LIMITS, "colab": {"max_concurrent": 1, "minutes_per_period": None, "period_days": 7}}
    o = Orchestrator(tmp_path / "o", reg, {"colab": Manual("colab", []), "github-actions": Fake("github-actions", [])}, Ledger(None, limits), clock=lambda: NOW)
    m = o.enqueue({"name": "manual", "kind": "benchmark", "needs": {"providers": ["colab"]}})
    g = o.enqueue({"name": "auto", "kind": "benchmark", "workflow": "x.yml"})
    n = o.step(tmp_path / "s")
    assert o.jobs[m]["state"] == "manual" and o.jobs[g]["state"] == "running" and n["manual"] == 1 and n["started"] == 1


def test_the_github_adapter_dispatches_only_literal_inputs_and_free_runners():
    calls = []

    def run(argv):
        calls.append(argv)
        return 0, "https://github.com/o/r/actions/runs/123"

    gh = GitHubProvider(run=run, dispatch_cmd=["dispatcher"])
    assert gh.can_run({"workflow": "bandwidth-ladder.yml", "runners": ["ubuntu-24.04-arm"]})[0]
    assert not gh.can_run({"workflow": "bandwidth-ladder.yml", "runners": ["ubuntu-24.04-8-cores"]})[0]
    assert not gh.can_run({"workflow": "../evil.sh"})[0]
    assert gh.submit({"workflow": "bandwidth-ladder.yml", "params": {"runtime_commit": "a" * 40}}) == "123"
    assert calls[0][:2] == ["dispatcher", "bandwidth-ladder.yml"] and calls[0][-1] == "runtime_commit=" + "a" * 40
    with pytest.raises(ValueError):
        gh.submit({"workflow": "x.yml", "params": {"a": "$(touch x)"}})
    with pytest.raises(ValueError):
        gh.submit({"workflow": "x.yml", "params": {"Bad Name": "1"}})


def test_the_schema_requires_zero_cost_rejects_unknown_fields_and_keys_on_content_not_on_time():
    assert schema.validate(record())["cost_eur"] == 0.0
    for bad in ({"cost_eur": 0.5}, {"extra": 1}, {"threads": "4"}, {"quality_status": "gut"}, {"cpu_model": None}):
        with pytest.raises(schema.SchemaError):
            schema.validate(record(**bad))
    assert schema.content_key(record()) == schema.content_key(record(measured_at="2027-01-01T00:00:00Z", decode_tokens_per_s=99.0))
    assert schema.content_key(record()) != schema.content_key(record(threads=2))
    assert schema.summarise([20.0, 22.0])["mean"] == 21.0 and schema.summarise([])["n"] == 0


def test_the_importer_stores_valid_records_once_and_reports_invalid_ones(tmp_path):
    src = tmp_path / "src"
    (src / "a").mkdir(parents=True)
    (src / "b").mkdir()
    (src / "a" / "summary.json").write_text(json.dumps([record()]), encoding="utf-8")
    (src / "b" / "summary.json").write_text(json.dumps([record(cost_eur=2.0)]), encoding="utf-8")
    store = tmp_path / "store"
    r = result_importer.import_dir(src, store)
    assert len(r["stored"]) == 1 and len(r["invalid"]) == 1
    again = result_importer.import_dir(src, store)
    assert again["stored"] == [] and len(again["skipped_duplicates"]) == 1
    assert result_importer.known_keys(store) == set(r["stored"])


def test_job_keys_ignore_ids_and_notes_but_not_parameters():
    a = {"name": "n", "kind": "benchmark", "workflow": "w.yml", "params": {"x": "1"}}
    assert job_key(a) == job_key({**a, "expected_minutes": 99, "note": "egal"}) and job_key(a) != job_key({**a, "params": {"x": "2"}})
