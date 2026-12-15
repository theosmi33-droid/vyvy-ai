"""tools/office_acceptance.py: the class follows the memory, a wrong file stops the run before anything is measured, a speed below the floor is a failed step, nothing is claimed as qualified."""

import json
import subprocess
import sys
from types import SimpleNamespace

from tools import office_acceptance as A
from vyvy_core import operating_profile as op


def test_the_class_follows_the_memory_unless_forced():
    assert A.decide_class(8_000_000_000, None) == "edge"
    assert A.decide_class(12_000_000_000, None) == "professional"
    assert A.decide_class(16_000_000_000, "edge") == "edge"
    assert A.decide_class(None, None) == "edge"


def test_each_class_has_exactly_one_main_profile():
    doc = op.load()
    assert A.main_profile(doc, "edge")["id"].startswith("edge-4gb/main/")
    assert A.main_profile(doc, "professional")["id"].startswith("professional-8gb/main/")


def test_a_file_that_is_not_the_frozen_file_stops_the_run_before_any_measurement(tmp_path):
    f = tmp_path / "x.gguf"
    f.write_bytes(b"not the frozen file")
    calls = []
    a = SimpleNamespace(gguf=str(f), bench="b", server="s", cls="edge", out=str(tmp_path / "r.json"))
    rep = A.run(a, runner=lambda *x, **k: calls.append(x))
    assert calls == [] and rep["steps"][0]["ok"] is False and len(rep["steps"]) == 1


def test_a_speed_below_the_floor_is_a_failed_step_and_the_label_is_never_qualified(tmp_path, monkeypatch):
    doc = op.load()
    prof = A.main_profile(doc, "edge")
    f = tmp_path / "x.gguf"
    f.write_bytes(b"frozen")
    monkeypatch.setattr(A, "sha256", lambda p: prof["model"]["sha256"])
    bench = json.dumps([{"n_prompt": 512, "n_gen": 0, "avg_ts": 90.0}, {"n_prompt": 0, "n_gen": 128, "avg_ts": 12.5}])

    def runner(argv, **k):
        if "real_chat_check.py" in " ".join(map(str, argv)):
            out = argv[argv.index("--out") + 1]
            open(out, "w").write(json.dumps({"verified": True, "label": "REAL_HARDWARE_VERIFIED", "steps": [{"step": "x", "ok": True}]}))
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, 0, bench, "")

    a = SimpleNamespace(gguf=str(f), bench="llama-bench", server="llama-server", cls="edge", out=str(tmp_path / "r.json"))
    rep = A.run(a, runner=runner)
    speed = next(s for s in rep["steps"] if s["step"].startswith("Erzeugungsgeschwindigkeit"))
    assert speed["ok"] is False and speed["detail"]["gemessen_tokens_je_s"] == 12.5
    assert next(s for s in rep["steps"] if s["step"].startswith("Produktstartweg"))["ok"] is True
    assert rep["label"] in ("REAL_HARDWARE_VERIFIED", "CLOUD_VERIFIED") and "QUALIFIED" not in rep["label"].replace("VERIFIED", "")
