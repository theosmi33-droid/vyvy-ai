"""The rebuild of the frozen own files (tools/rebuild_frozen.py): the plan comes from the operating profile, the chain is the documented one, a deviating file never reaches the consumer."""

import hashlib
import json
from pathlib import Path

import pytest

from tools import rebuild_frozen as R
from vyvy_core import operating_profile as op


def test_the_plan_is_the_profile_for_every_way_to_name_it():
    doc = op.load()
    for key, prefix in (("edge", "edge-4gb/main/"), ("professional", "professional-8gb/main/"), ("48203573862", "edge-4gb/main/"), ("48224502178", "professional-8gb/main/")):
        pl = R.plan(doc, key)
        prof = next(p for p in doc["profiles"] if p["id"] == pl["profile"])
        assert pl["profile"].startswith(prefix)
        assert (pl["sha256"], pl["bytes"], pl["runtime_commit"]) == (prof["model"]["sha256"], prof["model"]["bytes"], prof["runtime"]["commit"])
        assert (ROOT_OF(pl["record"])).is_file()


def ROOT_OF(rel):
    return Path(R.ROOT) / rel


def test_only_an_own_recipe_without_an_importance_matrix_can_be_rebuilt():
    doc = op.load()
    with pytest.raises(SystemExit):
        R.find_profile(doc, "edge-4gb/fallback/qwen3.5-4b")  # official file: nothing to rebuild
    with pytest.raises(SystemExit):
        R.find_profile(doc, "no-such-profile")
    with pytest.raises(SystemExit):
        R.find_profile(doc, "1234567890")
    doc2 = json.loads(json.dumps(doc))
    Q = R.quant_recipe
    rec = Q.load()
    rec["recipes"]["q40-ple-q3"]["imatrix"] = True
    orig = Q.load
    Q.load = lambda *a, **k: rec
    try:
        with pytest.raises(SystemExit):
            R.plan(doc2, "edge")
    finally:
        Q.load = orig


def test_the_chain_is_the_documented_one(tmp_path):
    pl = R.plan(op.load(), "edge")
    steps = dict(R.commands(pl, tmp_path / "w", Path("/src/llama"), "/bin/llama-quantize", python="/venv/python"))
    f = steps["fetch"]
    assert pl["original_revision"] in f and "--verify-sha" in f and "*.safetensors" in f
    c = steps["convert"]
    assert c[0] == "/venv/python" and c[1].endswith("convert_hf_to_gguf.py") and "--use-temp-file" in c and c[c.index("--outtype") + 1] == "bf16"
    q = steps["quantize"]
    assert q[0] == "/bin/llama-quantize" and q[1:3] == ["--tensor-type", "per_layer_token_embd=q3_k"] and q[-1] == "Q4_0" and q[-2].endswith(pl["file"])


def _fake(tmp_path, content: bytes):
    doc = json.loads(json.dumps(op.load()))
    p = next(x for x in doc["profiles"] if x["id"].startswith("edge-4gb/main/"))
    p["model"]["sha256"], p["model"]["bytes"] = hashlib.sha256(content).hexdigest(), len(content)
    return doc


def _stub(monkeypatch, content: bytes):
    def run(name, argv, watch=None):
        if name == "fetch":
            work = Path(argv[argv.index("--out") + 1])
            work.mkdir(parents=True, exist_ok=True)
            (work / "model.safetensors").write_bytes(b"x")
        elif name == "convert":
            (Path(argv[argv.index("--outfile") + 1])).write_bytes(b"bf16")
        elif name == "quantize":
            Path(argv[-2]).write_bytes(content)

    monkeypatch.setattr(R, "run", run)
    monkeypatch.setattr(R, "environment_drift", lambda *a, **k: [])
    monkeypatch.setattr(R, "toolchain_drift", lambda *a, **k: [])


def test_a_file_that_matches_the_profile_is_delivered(tmp_path, monkeypatch):
    doc = _fake(tmp_path, b"frozen")
    _stub(monkeypatch, b"frozen")
    assert R.build(doc, "edge", Path("/src"), "q", tmp_path / "w", tmp_path / "dest") == 0
    assert (tmp_path / "dest" / "q40-ple-q3.gguf").read_bytes() == b"frozen"
    assert not (tmp_path / "w" / "model-bf16.gguf").exists() and not (tmp_path / "w" / "orig").exists()


def test_a_deviating_file_is_deleted_and_never_delivered(tmp_path, monkeypatch, capsys):
    doc = _fake(tmp_path, b"frozen")
    _stub(monkeypatch, b"other!")
    assert R.build(doc, "edge", Path("/src"), "q", tmp_path / "w", tmp_path / "dest") == 3
    assert not list((tmp_path / "dest").glob("*.gguf")) and not (tmp_path / "w" / "q40-ple-q3.gguf").exists()
    assert "MISMATCH" in capsys.readouterr().out


def test_an_existing_correct_file_is_not_made_again(tmp_path, monkeypatch):
    doc = _fake(tmp_path, b"frozen")
    (tmp_path / "dest").mkdir()
    (tmp_path / "dest" / "q40-ple-q3.gguf").write_bytes(b"frozen")
    monkeypatch.setattr(R, "run", lambda *a: (_ for _ in ()).throw(AssertionError("nothing may run")))
    assert R.build(doc, "edge", Path("/src"), "q", tmp_path / "w", tmp_path / "dest") == 0


def test_the_pins_are_exact_and_cover_what_the_conversion_depends_on():
    lines = R.pins()
    assert all("==" in x for x in lines) and {x.split("==")[0] for x in lines} >= {"torch", "numpy", "sentencepiece", "transformers"}
    env = R.environment()
    assert set(env["bf16_sha256"]) == {p["id"] for p in op.load()["profiles"] if p["model"].get("recipe")}


def test_a_drifted_environment_ends_the_run_before_any_long_step(tmp_path, monkeypatch, capsys):
    doc = _fake(tmp_path, b"frozen")
    monkeypatch.setattr(R, "run", lambda *a: (_ for _ in ()).throw(AssertionError("nothing may run")))
    monkeypatch.setattr(R, "environment_drift", lambda *a, **k: ["transformers: 5.99.0 statt 5.27.1"])
    assert R.build(doc, "edge", Path("/src"), "q", tmp_path / "w", tmp_path / "dest") == 4
    assert "ENVIRONMENT_DRIFT" in capsys.readouterr().out


def test_drift_is_read_from_the_installed_versions():
    class Done:
        returncode = 0
        stdout = json.dumps({"torch": "2.11.0+cpu", "numpy": "2.2.6", "sentencepiece": "0.2.3", "transformers": "5.30.0"})
        stderr = ""

    assert R.environment_drift("py", runner=lambda *a, **k: Done()) == ["transformers: 5.30.0 statt 5.27.1"]


def test_the_compiler_of_the_proven_image_is_required_under_linux_only():
    class Done:
        returncode = 0
        stdout = "13.3.0\n"

    assert R.toolchain_drift(lambda *a, **k: Done(), system="linux") == [f"gcc: 13.3.0 statt 15.2.0 (Läuferabbild ubuntu-26.04)"]
    Done.stdout = "15.2.0\n"
    assert R.toolchain_drift(lambda *a, **k: Done(), system="linux") == []
    assert R.toolchain_drift(lambda *a, **k: Done(), system="win32") == [] and R.toolchain_drift(lambda *a, **k: Done(), system="darwin") == []


def test_a_long_stage_prints_a_heartbeat_line_and_a_failing_stage_stops_the_run(monkeypatch, capsys):
    import sys

    monkeypatch.setattr(R, "HEARTBEAT_SECONDS", 0.3)
    R.run("slow", [sys.executable, "-c", "import time; time.sleep(1.0)"])
    out = capsys.readouterr().out
    assert "[rebuild] slow" in out and "[heartbeat] slow" in out
    with pytest.raises(SystemExit):
        R.run("broken", [sys.executable, "-c", "raise SystemExit(5)"])


def test_the_conversion_can_run_inside_a_memory_cap_and_is_unchanged_without_one(monkeypatch, tmp_path):
    pl = R.plan(op.load(), "edge")
    monkeypatch.delenv("VYVY_CONVERT_WRAP", raising=False)
    plain = dict(R.commands(pl, tmp_path, Path("/src"), "q", python="py"))["convert"]
    assert plain[0] == "py"
    monkeypatch.setenv("VYVY_CONVERT_WRAP", "sudo systemd-run --scope -p MemoryMax=13G")
    wrapped = dict(R.commands(pl, tmp_path, Path("/src"), "q", python="py"))["convert"]
    assert wrapped[:4] == ["sudo", "systemd-run", "--scope", "-p"] and wrapped[-len(plain):] == plain


def test_a_stage_stops_before_it_runs_out_of_disk_and_the_numbers_are_named(tmp_path, capsys):
    from types import SimpleNamespace

    assert R.require_free(tmp_path, 1, "fetch") is True
    assert R.require_free(tmp_path, 10**18, "convert", free=lambda p: SimpleNamespace(free=5_000_000_000)) is False
    out = capsys.readouterr().out
    assert "INSUFFICIENT_DISK" in out and '"stage": "convert"' in out and '"free_gb": 5.0' in out


def test_the_original_sizes_come_from_the_recorded_weight_files():
    assert 10_000_000_000 < R.original_bytes("research/provenance/gemma-4-e2b-it-qat-unquantized.json") < 11_000_000_000
    assert 15_000_000_000 < R.original_bytes("research/provenance/gemma-4-e4b-it-qat-unquantized.json") < 17_000_000_000


def test_the_heartbeat_of_the_download_names_received_bytes_and_rate(tmp_path):
    (tmp_path / "a.safetensors").write_bytes(b"x" * 3_000_000)
    first = R.heartbeat_line("fetch", 30, watch=tmp_path)
    assert "received_mb=3" in first and "rate_mb_s=" in first
