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
    def run(name, argv):
        if name == "fetch":
            work = Path(argv[argv.index("--out") + 1])
            work.mkdir(parents=True, exist_ok=True)
            (work / "model.safetensors").write_bytes(b"x")
        elif name == "quantize":
            Path(argv[-2]).write_bytes(content)

    monkeypatch.setattr(R, "run", run)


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
