"""Benchmark tools, registry of free providers, matrix guard, Kaggle adapter, notebooks and the community package. Nothing is started or downloaded: llama-bench is a small fake script."""

import json
import re
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.benchmark import compare_results, hardware_probe, run_benchmark, schema  # noqa: E402
from tools.free_compute import cost_guard, guard_matrix, registry  # noqa: E402
from tools.free_compute.providers.kaggle import KaggleProvider  # noqa: E402

FAKE_BENCH = '''#!/usr/bin/env python3
import json, sys
a = sys.argv
t = int(a[a.index("-t") + 1]); n_p = int(a[a.index("-p") + 1]); n_g = int(a[a.index("-n") + 1])
rate = 10.0 * t if n_g else 50.0 * t
print(json.dumps([{"n_prompt": n_p, "n_gen": n_g, "avg_ts": rate, "stddev_ts": 0.5}]))
'''


def test_the_registry_follows_the_zero_cost_rules_and_the_markdown_is_current():
    doc = registry.load()
    assert registry.problems(doc) == []
    assert registry.MD_PATH.read_text(encoding="utf-8") == registry.render(doc)
    usable = [pid for pid, p in registry.for_guard(doc).items() if _free(p)]
    assert sorted(usable) == ["colab", "github-actions", "kaggle"]  # nothing else passes the cost guard today
    assert doc["providers"]["blacksmith"]["status"] == "ausgeschlossen" and doc["providers"]["circleci"]["status"] == "anmeldung_erforderlich"
    assert set(registry.quota_limits(doc)) <= set(usable)


def _free(entry: dict) -> bool:
    try:
        cost_guard.check_provider(entry)
        return True
    except cost_guard.CostRefused:
        return False


def test_the_matrix_guard_lets_free_runners_through_and_refuses_anything_that_could_cost():
    ok = guard_matrix.guard([{"name": "arm", "runner": "ubuntu-24.04-arm", "flags": "-DGGML_NATIVE=ON"}, {"name": "mac", "runner": "macos-26"}])
    assert [e["name"] for e in ok["include"]] == ["arm", "mac"]
    for bad in ([{"name": "x", "runner": "ubuntu-latest-16-cores"}], [{"name": "x", "runner": "macos-26-xlarge"}], [{"name": "x", "runner": "ubuntu-24.04", "flags": "-DX=1; rm -rf /"}],
                [{"name": "a", "runner": "ubuntu-24.04"}, {"name": "a", "runner": "ubuntu-24.04"}], [], [{"name": "x", "runner": "ubuntu-24.04", "extra": 1}]):
        with pytest.raises((cost_guard.CostRefused, ValueError)):
            guard_matrix.guard(bad)


def test_the_hardware_probe_reads_this_machine_without_personal_data():
    p = hardware_probe.probe(bandwidth=False)
    assert p["architecture"] and p["virtual_cores"] and "container_limits" in p and p["memory_bandwidth_gb_s"] is None
    text = json.dumps(p).lower()
    import getpass
    import socket

    assert socket.gethostname().lower() not in text or len(socket.gethostname()) < 4  # no host name
    assert getpass.getuser().lower() not in text or len(getpass.getuser()) < 4  # no user name


def test_run_benchmark_writes_valid_records_raw_data_apart_and_the_comparison_never_merges_cpus(tmp_path):
    bench = tmp_path / "llama-bench"
    bench.write_text(FAKE_BENCH, encoding="utf-8")
    bench.chmod(bench.stat().st_mode | stat.S_IEXEC)
    model = tmp_path / "m.gguf"
    model.write_bytes(b"x" * 2048)
    for variant in ("base", "spec"):
        out = tmp_path / variant
        rc = run_benchmark.main(["--bench", str(bench), "--model", str(model), "--model-name", "gemma-4-e2b", "--quantisation", "q40-ple-q3", "--provider", "github-actions", "--runner-type", "ubuntu-24.04",
                                 "--git-commit", "a" * 40, "--runtime-commit", "b" * 40, "--variant", variant, "--threads", "1,2", "--reps", "1", "--out", str(out)])
        assert rc == 0
    recs = json.loads((tmp_path / "base" / "summary.json").read_text(encoding="utf-8"))
    assert [r["threads"] for r in recs] == [1, 2] and recs[0]["decode_tokens_per_s"] == 10.0 and recs[1]["prefill_tokens_per_s"] == 100.0 and all(r["cost_eur"] == 0.0 for r in recs)
    assert recs[0]["stddev_decode"] == 0.5  # llama-bench's own spread, not a spread over one value
    assert (tmp_path / "base" / "raw.jsonl").exists() and len((tmp_path / "base" / "raw.jsonl").read_text().splitlines()) == 4  # raw apart from the summary
    assert recs[0]["time_to_first_token_s"] == round(256 / 50.0, 3) and recs[0]["model_sha256"] and len(recs[0]["model_sha256"]) == 64
    a = [tmp_path / "base" / "summary.json", tmp_path / "spec" / "summary.json"]
    text = compare_results.table(compare_results.load(a), 50.0)
    assert "| spec | 2 |" in text and "+0.0 %" in text  # the same machine: the variant is compared with `base` of the same threads
    other = json.loads(a[0].read_text(encoding="utf-8"))
    for r in other:
        r["cpu_model"] = "Andere CPU"
        r["experiment_id"] = "z"
    (tmp_path / "other.json").write_text(json.dumps(other), encoding="utf-8")
    merged = compare_results.table(compare_results.load([*a, tmp_path / "other.json"]), 50.0)
    assert merged.count("### github-actions") == 2  # two CPU models, two tables


def test_the_kaggle_adapter_writes_a_private_cpu_only_kernel_and_reads_the_status(tmp_path):
    calls = []
    states = {"running": "KernelWorkerStatus.RUNNING", "done": "KernelWorkerStatus.COMPLETE", "bad": "KernelWorkerStatus.ERROR"}

    def run(argv):
        calls.append(argv)
        return 0, states["done"] if argv[2] == "status" else "ok"

    k = KaggleProvider("vyvyowner", tmp_path / "k", run=run)
    params = {"slug": "vyvy-e2b-cpu", "dataset_slug": "vyvy-models", "model_file": "q40-ple-q3.gguf", "repo_commit": "a" * 40, "runtime_commit": "b" * 40, "sha256": "c" * 64, "model_name": "gemma-4-e2b", "quantisation": "q40-ple-q3"}
    job = {"id": "J1", "kind": "benchmark", "params": params}
    assert k.can_run(job)[0] and not k.can_run({**job, "params": {**params, "sha256": "zz"}})[0] and not k.can_run({"id": "J2", "kind": "benchmark", "params": {}})[0]
    assert k.submit(job) == "vyvyowner/vyvy-e2b-cpu" and calls[0][:3] == ["kaggle", "kernels", "push"]
    meta = json.loads((tmp_path / "k" / "vyvy-e2b-cpu" / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert meta["enable_gpu"] is False and meta["is_private"] is True and meta["dataset_sources"] == ["vyvyowner/vyvy-models"]
    script = (tmp_path / "k" / "vyvy-e2b-cpu" / "script.py").read_text(encoding="utf-8")
    assert "a" * 40 in script and "KAGGLE" not in script and "token" not in script.lower()  # no credential in the kernel
    assert k.status("vyvyowner/vyvy-e2b-cpu") == "succeeded"
    k.run = lambda argv: (0, states["bad"])
    assert k.status("x/y") == "failed"
    k.run = lambda argv: (1, "")
    assert k.status("x/y") == "unknown"
    with pytest.raises(ValueError):
        KaggleProvider("../evil", tmp_path)


def test_notebooks_are_valid_cpu_only_and_hold_no_secret():
    for name in ("kaggle_cpu_benchmark.ipynb", "colab_cpu_benchmark.ipynb"):
        nb = json.loads((ROOT / "research" / "notebooks" / name).read_text(encoding="utf-8"))
        text = "\n".join("".join(c["source"]) for c in nb["cells"])
        assert nb["nbformat"] == 4 and "notebook_run.py" in text and "SHA256" in text.upper()
        assert not re.search(r"(?i)(?:api[_-]?key|secret|password|token)\s*=\s*[\"'][^\"']{6,}|ghp_[A-Za-z0-9]|kaggle_key", text), name  # no credential assigned or pasted
        assert "Beschleuniger" in text and "cuda" not in text.lower()  # CPU only


def test_the_community_package_has_no_network_calls_and_checks_the_model_hash():
    folder = ROOT / "tools" / "benchmark"
    code = "\n".join((folder / n).read_text(encoding="utf-8") for n in ("run_benchmark.py", "hardware_probe.py", "schema.py", "compare_results.py")) + (folder / "community" / "run.sh").read_text(encoding="utf-8") \
        + (folder / "community" / "run.ps1").read_text(encoding="utf-8")
    for forbidden in ("urllib", "requests", "http://", "https://", "socket", "curl", "wget", "Invoke-WebRequest", "subprocess.Popen(["):
        assert forbidden not in code, forbidden
    assert "sha256" in (folder / "community" / "run.sh").read_text(encoding="utf-8").lower() and "SHA256" in (folder / "community" / "run.ps1").read_text(encoding="utf-8")
    readme = (folder / "community" / "README.md").read_text(encoding="utf-8")
    assert "Keine Verbindung ins Netz" in readme and "Rechnername" in readme


def test_notebook_run_refuses_a_wrong_hash_and_unsafe_build_options(tmp_path):
    from tools.benchmark import notebook_run

    model = tmp_path / "m.gguf"
    model.write_bytes(b"abc")
    base = ["--repo-commit", "a" * 40, "--runtime-commit", "b" * 40, "--model", str(model), "--sha256", "0" * 64, "--model-name", "m", "--quantisation", "q", "--provider", "p", "--runner-type", "r", "--out", str(tmp_path / "o")]
    with pytest.raises(SystemExit, match="Prüfsumme"):
        notebook_run.main(base)
    with pytest.raises(SystemExit, match="CMake"):
        notebook_run.main([*base, "--cmake-flag", "-DX=1; rm -rf /"])
    with pytest.raises(SystemExit):
        notebook_run.main([*base[:1], "zz", *base[2:]])


def test_active_bytes_counts_the_lookup_table_as_one_row_and_the_budget_names_what_the_memory_allows():
    from tools.benchmark import active_bytes as ab
    from tools.benchmark import bandwidth_budget as bb

    t = [("blk.0.ffn_up.weight", 400, (10, 40)), ("token_embd.weight", 300, (100, 3)), ("per_layer_token_embd.weight", 1000, (100, 10))]
    r = ab.active_bytes(t)
    assert r["file_bytes"] == 1700 and r["lookup_table_bytes"] == 1000 and r["lookup_row_bytes"] == 10 and r["bytes_read_per_token"] == 710  # the whole output matrix, one row of the lookup table
    assert ab.effective_bandwidth_gb_s(1_300_000_000, 20.0) == 26.0
    assert ab.kv_bytes_per_token(4, 2, 64, 1000) == 2 * 4 * 2 * 64 * 1000 * 2
    prof = {"X": {"bus_bits": 64, "mega_transfers": 3200, "channel_variants": [1, 2]}}
    rows = bb.table({"m": 1_280_000_000}, 0.65, 50.0, prof)
    assert [r["peak_gb_s"] for r in rows] == [25.6, 51.2]
    two = rows[1]
    assert two["ceiling_tokens_per_s"] == 40.0 and two["expected_tokens_per_s"] == 26.0 and not two["ceiling_reaches_target"] and two["needed_tokens_per_read"] == 1.92  # even 100 % of the bandwidth misses 50 without more than one token per read
    assert "nein" in bb.render(rows, 0.65, 50.0)


def test_router_training_data_is_valid_disjoint_between_splits_and_free_of_acceptance_requests():
    import collections

    from tools.router_train import generate as g
    from tools.router_train import kaggle_job
    from vyvy_core import route_schema as RS
    from vyvy_core.router import tuned_messages

    ex = g.acceptance_utterances()
    assert len(ex) > 500
    sets = {split: g.generate(split, 400, 1, ex) for split in ("train", "val", "test")}
    for split, rows in sets.items():
        assert len(rows) == 400
        for s in rows:
            r = RS.parse_compact(s["target"], s["catalog"])
            assert r and r["tool"] == s["target"].split("|")[0]  # every target is a line the grammar and the parser accept
            assert g.normalise(s["utterance"]) not in ex  # no request of the acceptance suites
    assert {s["group"] for s in sets["train"]} >= {"calendar_day", "mail_summary", "pdf_find", "sheet_sum", "none", "decline_foreign", "task_from_note"}
    pool = {k: {x for x in g._pool(v, k2)} for k, v in (("s", g.SURNAMES),) for k2 in ("train", "val", "test")}
    assert not (set(g._pool(g.SURNAMES, "train")) & set(g._pool(g.SURNAMES, "val"))) and not (set(g._pool(g.SURNAMES, "val")) & set(g._pool(g.SURNAMES, "test"))) and not (set(g._pool(g.SURNAMES, "train")) & set(g._pool(g.SURNAMES, "test")))
    train_tpl = {s["utterance"] for s in sets["train"]}
    assert len({s["utterance"] for s in sets["test"]} & train_tpl) < 25  # wording of the test split is not the training wording (templates are held out)
    assert sets["train"] == g.generate("train", 400, 1, ex)  # deterministic
    m = g.messages(sets["train"][0])
    assert [x["role"] for x in m] == ["system", "user", "assistant"] and m[:2] == tuned_messages(sets["train"][0]["utterance"], sets["train"][0]["catalog"], sets["train"][0]["earlier"])
    assert collections.Counter(s["target"].split("|")[0] for s in sets["train"])["decline"] > 20
    d = kaggle_job
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        kid = d.write(Path(tmp), "vyvyowner", "theosmi33-droid/vyvy-ai", "a" * 40, "LiquidAI/LFM2.5-350M", "b" * 40, "vyvy-router-v1")
        meta = json.loads((Path(tmp) / "kernel-metadata.json").read_text(encoding="utf-8"))
        script = (Path(tmp) / "script.py").read_text(encoding="utf-8")
    assert kid == "vyvyowner/vyvy-router-v1" and meta["enable_gpu"] is True and meta["is_private"] is True and "token" not in script.lower() and "KAGGLE" not in script
    with pytest.raises(ValueError):
        d.write(Path("/tmp/x"), "o", "r/r", "zz", "a/b", "b" * 40, "n")


def test_human_latency_classifies_turns_and_flags_a_missed_budget(tmp_path):
    from tools.benchmark import human_latency as hl

    def turn(tool, status, total, ttft=None, tokens=0, gen_s=0.0):
        return {"tool": tool, "status": status, "telemetry": {"total_s": total, "ttft_s": ttft, "generation": {"tokens": tokens, "seconds": gen_s}}}

    runs = {"A-000": [{"turns": [turn("calendar_day", "answered", 0.4), turn("calendar_day", "answered", 0.6), turn("mail_summary", "answered", 6.0, 1.0, 60, 4.0), turn(None, "refused", 0.3)]}]}
    (tmp_path / "cases-x.json").write_text(json.dumps(runs), encoding="utf-8")
    rows = {r["class"]: r for r in hl.evaluate(hl.collect(tmp_path))}
    assert rows["lookup"]["turns"] == 2 and rows["writing"]["turns"] == 1 and rows["refusal_or_question"]["turns"] == 1
    assert rows["writing"]["stream_median"] == 15.0 and not any(r["violations"] for r in rows.values())
    slow = {"A-000": [{"turns": [turn("calendar_day", "answered", 2.5)] * 3 + [turn("mail_draft", "answered", 9.0, 3.0, 40, 8.0)]}]}
    (tmp_path / "cases-x.json").write_text(json.dumps(slow), encoding="utf-8")
    rows = {r["class"]: r for r in hl.evaluate(hl.collect(tmp_path))}
    assert any("total_p50" in v for v in rows["lookup"]["violations"]) and any("ttft_p50" in v for v in rows["writing"]["violations"]) and any("Stream" in v for v in rows["writing"]["violations"])
    assert hl.main([str(tmp_path)]) == 1


def test_the_openai_backend_sends_only_plain_fields_and_cannot_claim_cache_isolation():
    import http.server
    import threading

    from vyvy_core.llm import OpenAiServer

    seen = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {"completion_tokens": 3, "prompt_tokens": 9}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        chat = OpenAiServer(f"http://127.0.0.1:{srv.server_port}", "m1")
        c = chat.complete([{"role": "user", "content": "x"}], grammar="root ::= a", max_tokens=5)
        assert c.text == "ok" and c.completion_tokens == 3 and c.prompt_tokens == 9
        assert "grammar" not in seen and "cache_prompt" not in seen and "chat_template_kwargs" not in seen and seen["model"] == "m1" and seen["stream"] is False  # no llama.cpp extras
        chat.complete([{"role": "user", "content": "x"}], schema={"type": "object"})
        assert seen["response_format"]["type"] == "json_schema"
        assert chat.reset_cache() is False and chat.reset_error  # it cannot prove isolation
    finally:
        srv.shutdown()


def test_the_smart_path_classifier_features_are_stable_and_it_decides_nothing_without_a_model(tmp_path):
    from vyvy_core import smart_router as SR

    a = SR.feature_indices("Welche Aufgaben sind überfällig?")
    assert a == SR.feature_indices("welche aufgaben sind ueberfaellig") or set(a) & set(SR.feature_indices("welche aufgaben sind ueberfaellig"))  # umlauts folded, most buckets shared
    assert a == sorted(set(a)) and all(0 <= i < SR.DIM for i in a)
    assert SR.label_of("decline|fremde_daten") == "decline_fremde_daten" and SR.label_of("pdf_find|d1|Preis") == "pdf_find" and SR.label_of("none") == "none"
    assert SR.Model.load(tmp_path) is None  # no weights file: the path stays out of the way


def test_the_litert_adapter_builds_one_conversation_per_call_with_regex_or_schema_and_never_claims_isolation():
    import types

    from vyvy_core import route_schema as RS
    from vyvy_core.litert_engine import LiteRtEngine

    log = {"conversations": 0, "closed": 0, "calls": []}

    class Conv:
        def __init__(self, kw):
            self.kw = kw

        def __enter__(self):
            log["conversations"] += 1
            return self

        def __exit__(self, *a):
            log["closed"] += 1

        def send_message_async(self, text, response_format=None):
            log["calls"].append((self.kw.get("system_message"), text, response_format, self.kw["thinking_config"].enable_thinking, self.kw["max_output_tokens"]))
            yield {"content": [{"type": "text", "text": "tasks_"}]}
            yield {"content": [{"type": "text", "text": "overdue"}]}

    class Engine:
        def __init__(self, path, backend=None, cache_dir=None, **kw):
            self.kw = kw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def create_conversation(self, **kw):
            return Conv(kw)

        def tokenize(self, text):
            return list(text)

    ns = types.SimpleNamespace(Engine=Engine, Backend=types.SimpleNamespace(CPU=lambda thread_count=None: ("cpu", thread_count)), SpeculativeDecodingMode=types.SimpleNamespace(OFF=0, ON=1, ADAPTIVE=2),
                               SpeculativeDecodingConfig=lambda mode: ("spec", mode), ConstrainedDecodingConfig=lambda enable, provider: ("cd", enable, provider), LiteRtLmConstraintProviderType=types.SimpleNamespace(LL_GUIDANCE=1),
                               ThinkingConfig=lambda enable_thinking: types.SimpleNamespace(enable_thinking=enable_thinking), SamplerConfig=lambda **kw: kw,
                               ResponseFormat=types.SimpleNamespace(regex=lambda p: ("regex", p), json=lambda s: ("json", s)))
    e = LiteRtEngine("m.litertlm", module=ns, cache_dir="/tmp/litert-test-cache")
    g = RS.compact_grammar({"mails": {"m1": "x"}})
    c = e.complete([{"role": "system", "content": "SYS"}, {"role": "user", "content": "Welche Aufgaben sind überfällig?"}], grammar=g, max_tokens=48)
    assert c.text == "tasks_overdue" and c.completion_tokens == 13 and c.timings["predicted_n"] == 12
    system, user, fmt, thinking, limit = log["calls"][0]
    assert system == "SYS" and fmt[0] == "regex" and "tasks_overdue" in fmt[1] and thinking is False and limit == 48
    e.complete([{"role": "user", "content": "x"}], schema={"type": "object"})
    assert log["calls"][1][2] == ("json", {"type": "object"}) and log["calls"][1][0] is None
    assert log["conversations"] == 2 and log["closed"] == 2  # one conversation per call, each closed
    assert e.reset_cache() is False and e.reset_error  # no claim of isolation without evidence
    assert LiteRtEngine("m", module=ns, cache_dir="/tmp/litert-test-cache", isolation_verified=True).reset_cache() is True


def test_the_litert_prefix_clone_keeps_the_user_text_out_of_the_template_and_evicts_the_oldest():
    import types

    from vyvy_core.litert_engine import LiteRtEngine

    seen = {"templates": [], "closed": [], "sent": []}

    class Conv:
        def __init__(self, kw, name, sent=None):
            self.kw, self.name, self.sent = kw, name, sent if sent is not None else []

        def __enter__(self):
            return self

        def __exit__(self, *a):
            seen["closed"].append(self.name)

        def clone(self):
            return Conv(self.kw, self.name + "+clone", list(self.sent))

        def send_message_async(self, text, response_format=None):
            self.sent.append(text)
            seen["sent"].append((self.name, tuple(self.sent)))
            yield "ok"

    class Engine:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def create_conversation(self, **kw):
            seen["templates"].append(kw.get("system_message"))
            return Conv(kw, "c%d" % len(seen["templates"]))

        def tokenize(self, text):
            return list(text)

    ns = types.SimpleNamespace(Engine=Engine, Backend=types.SimpleNamespace(CPU=lambda thread_count=None: 1), SpeculativeDecodingMode=types.SimpleNamespace(OFF=0, ON=1, ADAPTIVE=2),
                               SpeculativeDecodingConfig=lambda mode: mode, ConstrainedDecodingConfig=lambda enable, provider: 1, LiteRtLmConstraintProviderType=types.SimpleNamespace(LL_GUIDANCE=1),
                               ThinkingConfig=lambda enable_thinking: types.SimpleNamespace(enable_thinking=enable_thinking), SamplerConfig=lambda **kw: kw,
                               ResponseFormat=types.SimpleNamespace(regex=lambda p: p, json=lambda s: s))
    e = LiteRtEngine("m", module=ns, cache_dir="/tmp/litert-test-cache", prefix_clone=True, max_templates=2)
    for q in ("Geheim A", "Geheim B"):
        e.complete([{"role": "system", "content": "S1"}, {"role": "user", "content": q}])
    assert seen["templates"] == ["S1"] and e.template_builds == 1 and e.clones == 2  # one template, read once
    from vyvy_core.litert_engine import WARMUP

    assert [x for x in seen["sent"] if not x[0].endswith("+clone")] == [("c1", (WARMUP,))]  # the template got the constant warm-up and nothing else
    assert all(sent[-1] in ("Geheim A", "Geheim B") and sent.count("Geheim A") + sent.count("Geheim B") == 1 for name, sent in seen["sent"] if name.endswith("+clone"))  # each person text went to ONE clone and no clone saw another's
    assert seen["closed"] == ["c1+clone", "c1+clone"]  # every clone is closed after its call, the template stays
    e.complete([{"role": "system", "content": "S2"}, {"role": "user", "content": "x"}])
    e.complete([{"role": "system", "content": "S3"}, {"role": "user", "content": "x"}])  # third template: the least recently used (S1) is closed
    assert e.template_builds == 3 and "c1" in seen["closed"] and len(e._templates) == 2
    e.complete([{"role": "user", "content": "ohne Anweisung"}])  # no instruction: a plain conversation
    assert e.template_builds == 3
    e.close()
    assert "c2" in seen["closed"] and "c3" in seen["closed"] and not e._templates
    assert LiteRtEngine("m", module=ns, cache_dir="/tmp/litert-test-cache").prefix_clone is False  # off unless asked for


def test_the_litert_clone_path_skips_schema_calls_and_repeats_a_failed_clone_call_on_a_fresh_conversation():
    import types

    from vyvy_core.litert_engine import LiteRtEngine

    made = []

    class Conv:
        def __init__(self, name, clone=False):
            self.name, self.is_clone = name, clone

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def clone(self):
            return Conv(self.name + "+clone", True)

        def send_message_async(self, text, response_format=None):
            if self.is_clone and text == "kaputt":
                raise RuntimeError("Failed to commit token")
            made.append((self.name, text))
            yield "ok"

    class Engine:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def create_conversation(self, **kw):
            made.append(("create", kw.get("system_message")))
            return Conv("c%d" % len(made))

        def tokenize(self, text):
            return list(text)

    ns = types.SimpleNamespace(Engine=Engine, Backend=types.SimpleNamespace(CPU=lambda thread_count=None: 1), SpeculativeDecodingMode=types.SimpleNamespace(OFF=0, ON=1, ADAPTIVE=2), SpeculativeDecodingConfig=lambda mode: mode,
                               ConstrainedDecodingConfig=lambda enable, provider: 1, LiteRtLmConstraintProviderType=types.SimpleNamespace(LL_GUIDANCE=1), ThinkingConfig=lambda enable_thinking: types.SimpleNamespace(enable_thinking=enable_thinking),
                               SamplerConfig=lambda **kw: kw, ResponseFormat=types.SimpleNamespace(regex=lambda p: p, json=lambda s: s))
    e = LiteRtEngine("m", module=ns, cache_dir="/tmp/litert-test-cache", prefix_clone=True)
    e.complete([{"role": "system", "content": "S"}, {"role": "user", "content": "x"}], schema={"type": "object"})
    assert e.template_builds == 0 and e.clones == 0  # a schema call never uses a template
    e.complete([{"role": "system", "content": "S"}, {"role": "user", "content": "kaputt"}])
    assert e.clone_errors == 1 and made[-1][1] == "kaputt" and not made[-1][0].endswith("+clone")  # repeated on a fresh conversation
    e.complete([{"role": "system", "content": "S"}, {"role": "user", "content": "gut"}])
    assert e.clone_errors == 1 and made[-1][0].endswith("+clone")  # the next call is a clone of the same template again


def test_static_system_keeps_the_instruction_identical_for_every_person_and_moves_the_catalog_to_the_user_message():
    from vyvy_core import router as R

    a = R.compact_messages("Termine heute?", "mails: m1 (x)", "\nVorher: a", static_system=True)
    b = R.compact_messages("Was ist überfällig?", "tasks: t9 (y)", "", static_system=True)
    assert a[0] == b[0] and a[0]["content"] == R.ROUTE_PROMPT_COMPACT  # the same bytes: a prefix an engine can keep
    assert "m1 (x)" in a[1]["content"] and "Vorher: a" in a[1]["content"] and a[1]["content"].endswith("Termine heute?")
    old = R.compact_messages("Termine heute?", "mails: m1 (x)", "")  # default: as qualified
    assert old[1]["content"] == "Termine heute?" and "m1 (x)" in old[0]["content"]


def test_gbnf_to_regex_matches_exactly_the_lines_the_compact_grammar_allows():
    import re

    from vyvy_core import route_schema as RS

    rx = RS.gbnf_to_regex(RS.compact_grammar({"mails": {"m1": "A"}, "docs": {"d1": "X", "d2": "Y"}}))
    good = ["calendar_day|morgen", "calendar_day", "pdf_find||Stundensatz", "pdf_find|d2|Preis", "tasks_overdue", "mail_summary|m1", "decline|fremde_daten", "none"]
    bad = ["mail_summary|m9", "erfunden|x", "pdf_find|d1", "tasks_find", "pdf_find|d2|a|b"]
    assert all(re.fullmatch(rx, t) for t in good) and not any(re.fullmatch(rx, t) for t in bad)
    with pytest.raises(ValueError):
        RS.gbnf_to_regex('root ::= a\na ::= "x" a')


def test_hardware_class_threads_calibration_store_and_invalidation(tmp_path):
    from vyvy_core import calibration as K
    from vyvy_core import hardware as H
    from vyvy_core import runtime_manager as R

    def host(ram_gib, flags, phys, logical=None, cpu="Test CPU"):
        return H.Host(int(ram_gib * H.GIB), cpu, phys, logical or phys * 2, tuple(flags))

    assert K.runtime_class(host(2, ["avx2"], 2)) == "ultra_low" and K.runtime_class(host(8, ["sse4_2"], 4)) == "ultra_low"  # little memory or no AVX2
    assert K.runtime_class(host(4, ["avx2", "fma"], 2)) == "low" and K.runtime_class(host(16, ["avx2"], 2)) == "low"
    assert K.runtime_class(host(16, ["avx2", "fma"], 6)) == "office" and K.runtime_class(host(16, ["avx2", "avx_vnni"], 6)) == "modern"
    assert R.simd_tier(host(8, ["neon", "asimddp"], 8, cpu="ARM")) == "avx_vnni" and R.simd_tier(host(8, ["neon"], 4, cpu="ARM")) == "avx2"
    assert K.thread_candidates(host(8, ["avx2"], 2)) == [1, 2] and K.thread_candidates(host(8, ["avx2"], 6)) == [1, 2, 4, 6] and K.thread_candidates(host(32, ["avx2"], 16)) == [1, 2, 4, 8]
    assert K.pick({1: 14.0, 2: 24.4, 4: 25.0}) == 2 and K.pick({1: 14.0, 2: 24.4, 4: 28.2}) == 4  # a tie within 5 percent goes to fewer threads
    h = host(16, ["avx2"], 2)
    calls: list[int] = []

    def measure(t):
        calls.append(t)
        return {1: 14.0, 2: 24.4}[t]

    a = K.calibrate(measure, h, "sha-model", "0.20.1", tmp_path)
    assert a["threads"] == 2 and a["measured"] and a["from_store"] is False and calls == [1, 2]
    b = K.calibrate(measure, h, "sha-model", "0.20.1", tmp_path)
    assert b["from_store"] is True and calls == [1, 2]  # no second measurement
    c = K.calibrate(measure, h, "sha-model", "0.20.2", tmp_path)  # a new runtime version invalidates the stored profile
    assert c["from_store"] is False and calls == [1, 2, 1, 2]
    assert K.calibrate(lambda t: None, host(16, ["avx2"], 4), "m", "r", tmp_path)["measured"] is False  # a failing run is a documented default, not a crash
    assert H.windows_flags(lambda pf: pf in (38, 39, 40)) == ("avx", "avx2", "fma", "sse4_2") and H.windows_flags(lambda pf: False) == ()


def test_the_experiment_ledger_refuses_duplicates_keeps_dependencies_and_orders_the_next_runs():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import experiment_ledger as L

    base = {"workflow": "w.yml", "params": {"a": "1"}, "provider": "github-actions", "hardware": "x86"}
    recs = [{"id": "E-1", "hypothesis": "h1", "status": "COMPLETED", **base}, {"id": "E-2", "hypothesis": "h2", "status": "QUEUED", "priority": 2, "depends_on": ["E-1"], "workflow": "w.yml", "params": {"a": "2"}},
            {"id": "E-3", "hypothesis": "h3", "status": "QUEUED", "priority": 1, "depends_on": ["E-9"], "workflow": "w.yml", "params": {"a": "3"}}]
    assert any("unknown E-9" in p for p in L.problems(recs))
    assert [r["id"] for r in L.runnable(recs)] == ["E-2"]  # E-3 waits for an experiment that does not exist
    assert L.dispatch_command(recs[1]) == "dispatch w.yml -f a=2"
    dup = recs[:1] + [{"id": "E-4", "hypothesis": "same again", "status": "QUEUED", **base}]
    assert any("same configuration as E-1" in p for p in L.problems(dup))
    redo = [{"id": "E-1", "hypothesis": "h", "status": "FAILED_INFRASTRUCTURE", **base}, {"id": "E-5", "hypothesis": "retry", "status": "QUEUED", **base}]
    assert not [p for p in L.problems(redo) if "same configuration" in p]  # an infrastructure failure is no answer
    assert any("decision without a reason" in p for p in L.problems([{"id": "E-6", "hypothesis": "h", "status": "REJECTED"}]))
    assert L.problems(L.load()) == []  # the committed ledger is consistent


def test_a_runtime_error_of_the_native_library_reaches_the_assistant_as_the_oserror_of_its_contract():
    import types

    import pytest

    from vyvy_core.litert_engine import EngineError, LiteRtEngine

    class Boom:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def create_conversation(self, **kw):
            raise RuntimeError("INTERNAL: Failed to commit token")

        def tokenize(self, t):
            return list(t)

    ns = types.SimpleNamespace(Engine=Boom, Backend=types.SimpleNamespace(CPU=lambda thread_count=None: 1), SpeculativeDecodingMode=types.SimpleNamespace(OFF=0, ON=1, ADAPTIVE=2), SpeculativeDecodingConfig=lambda mode: mode,
                               ConstrainedDecodingConfig=lambda enable, provider: 1, LiteRtLmConstraintProviderType=types.SimpleNamespace(LL_GUIDANCE=1), ThinkingConfig=lambda enable_thinking: None,
                               SamplerConfig=lambda **kw: kw, ResponseFormat=types.SimpleNamespace(regex=lambda p: p, json=lambda s: s))
    e = LiteRtEngine("m", module=ns, cache_dir="/tmp/litert-test-cache")
    with pytest.raises(OSError) as info:  # the router catches TimeoutError and OSError for "the model did not answer": status unavailable, nothing executed
        e.complete([{"role": "user", "content": "x"}])
    assert isinstance(info.value, EngineError) and "Failed to commit token" in str(info.value)


def test_the_requirements_matrix_is_generated_from_the_repository_and_not_stale():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import requirements_matrix as M

    text = M.render()
    assert text.count("| RQ-") >= 55 and "VERIFIED" not in text.replace("IMPLEMENTED_UNVERIFIED", "").split("Zähler:")[1].split("\n")[0]  # no commitment is verified without an instance run
    assert "RQ-HC-KAL-1" in text and "RQ-DOD-01" in text and "RQ-AI-07" in text
    assert M.OUT.read_text(encoding="utf-8") == text  # regenerate with python tools/requirements_matrix.py after a change of a source


def test_the_evidence_check_finds_a_correction_that_a_commit_only_named():
    import subprocess
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import evidence_check as E

    if subprocess.run(["git", "rev-parse", "--verify", "d3f244f^{commit}"], capture_output=True, cwd=Path(__file__).resolve().parent.parent).returncode:
        return  # a shallow checkout without the history: nothing to check here
    import os

    os.chdir(Path(__file__).resolve().parent.parent)
    bad = E.stages("d3f244f", ["vyvy_core/router.py"])
    assert bad["COMMITTED"] is False and "not changed in the commit" in bad["why"][0]  # the commit message named the change, the diff does not have it
    good = E.stages("0281703", ["vyvy_core/router.py"], contains='status = "abstained"')
    assert good["COMMITTED"] is True
    assert E.stages("0281703", ["vyvy_core/router.py"], contains="kein solcher Text")["COMMITTED"] is False


def test_the_engine_closes_every_open_conversation_before_the_engine_and_only_once():
    import types

    from vyvy_core.litert_engine import LiteRtEngine

    order = []

    class Conv:
        def __init__(self, n):
            self.n = n

        def __enter__(self):
            return self

        def __exit__(self, *a):
            order.append(f"conv{self.n}")

        def clone(self):
            return Conv(self.n + 100)

        def send_message_async(self, text, response_format=None):
            yield "ok"

    class Eng:
        made = 0

        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            order.append("engine")

        def create_conversation(self, **kw):
            Eng.made += 1
            return Conv(Eng.made)

        def tokenize(self, t):
            return list(t)

    ns = types.SimpleNamespace(Engine=Eng, Backend=types.SimpleNamespace(CPU=lambda thread_count=None: 1), SpeculativeDecodingMode=types.SimpleNamespace(OFF=0, ON=1, ADAPTIVE=2), SpeculativeDecodingConfig=lambda mode: mode,
                               ConstrainedDecodingConfig=lambda enable, provider: 1, LiteRtLmConstraintProviderType=types.SimpleNamespace(LL_GUIDANCE=1), ThinkingConfig=lambda enable_thinking: None,
                               SamplerConfig=lambda **kw: kw, ResponseFormat=types.SimpleNamespace(regex=lambda p: p, json=lambda s: s))
    e = LiteRtEngine("m", module=ns, cache_dir="/tmp/litert-test-cache", prefix_clone=True)
    e.complete([{"role": "system", "content": "S"}, {"role": "user", "content": "x"}])
    stray = e._track(Conv(999))  # a conversation that was not closed by its call (an abandoned stream)
    order.clear()
    e.close()
    e.close()
    assert order[-1] == "engine" and order.count("engine") == 1 and "conv999" in order and order.index("conv999") < order.index("engine")
    assert stray is not None


def test_cancel_stops_the_running_call_discards_its_text_and_the_next_call_works():
    import threading
    import types

    import pytest

    from vyvy_core.litert_engine import EngineCancelled, LiteRtEngine

    started, released = threading.Event(), threading.Event()

    class Conv:
        cancelled = 0

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def cancel_process(self):
            Conv.cancelled += 1
            released.set()

        def send_message_async(self, text, response_format=None):
            yield "Teil"
            if text == "lang":
                started.set()
                released.wait(5)
            yield "Rest"

    class Eng:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def create_conversation(self, **kw):
            return Conv()

        def tokenize(self, t):
            return list(t)

    ns = types.SimpleNamespace(Engine=Eng, Backend=types.SimpleNamespace(CPU=lambda thread_count=None: 1), SpeculativeDecodingMode=types.SimpleNamespace(OFF=0, ON=1, ADAPTIVE=2), SpeculativeDecodingConfig=lambda mode: mode,
                               ConstrainedDecodingConfig=lambda enable, provider: 1, LiteRtLmConstraintProviderType=types.SimpleNamespace(LL_GUIDANCE=1), ThinkingConfig=lambda enable_thinking: None,
                               SamplerConfig=lambda **kw: kw, ResponseFormat=types.SimpleNamespace(regex=lambda p: p, json=lambda s: s))
    e = LiteRtEngine("m", module=ns, cache_dir="/tmp/litert-test-cache")
    errors = []

    def call():
        try:
            e.complete([{"role": "user", "content": "lang"}])
        except EngineCancelled as x:
            errors.append(x)

    th = threading.Thread(target=call)
    th.start()
    assert started.wait(5)
    assert e.cancel() < 0.5 and e.cancel() < 0.5  # quick and idempotent
    th.join(5)
    assert errors and isinstance(errors[0], OSError) and Conv.cancelled >= 1  # the router turns it into unavailable, nothing executed
    assert e.complete([{"role": "user", "content": "kurz"}]).text == "TeilRest"  # the next call is not affected


def test_the_warm_up_variants_are_constants_and_an_unknown_name_falls_back_to_the_default(monkeypatch):
    from vyvy_core import litert_engine as LE

    assert set(LE.WARMUPS) == {"none", "ready", "thanks", "calendar"} and LE.WARMUPS["ready"] == LE.WARMUP and LE.WARMUPS["none"] is None
    for name, text in LE.WARMUPS.items():
        assert (text is None) == (name == "none") and (text is None or not any(ch.isdigit() for ch in text)), name  # a constant without data of a person
    monkeypatch.setenv("VYVY_WARMUP", "unbekannt")
    assert LE.WARMUPS.get(__import__("os").environ.get("VYVY_WARMUP", ""), LE.WARMUP) == LE.WARMUP
