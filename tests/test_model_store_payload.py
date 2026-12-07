import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import model_store_payload as pl  # noqa: E402


def test_candidate_replaces_the_ingest_weights_but_keeps_the_evidence(tmp_path):
    parts, cand, rep = tmp_path / "p", tmp_path / "c", tmp_path / "r"
    for d in (parts / "g0", cand / "x", rep):
        d.mkdir(parents=True)
    (parts / "g0" / "s.backbone.safetensors").write_bytes(b"w")
    (parts / "g0" / "s.stats.npz").write_bytes(b"s")
    (parts / "g0" / "manifest-group0.json").write_text("{}")
    (cand / "model.safetensors.index.json").write_text("{}")
    (cand / "x" / "model-00001.safetensors").write_bytes(b"w")
    (rep / "probe-report.json").write_text("{}")
    out = tmp_path / "o"
    res = pl.qwen4(parts, cand, rep, out)
    names = sorted(p.name for p in out.iterdir())
    assert res["candidate_included"] and "ingest__s.backbone.safetensors" not in names
    assert {"candidate__model.safetensors.index.json", "candidate__x__model-00001.safetensors", "ingest__s.stats.npz", "ingest__manifest-group0.json", "reports__probe-report.json"} <= set(names)
    assert all((out / n).is_file() for n in names) and not any(p.is_dir() for p in out.iterdir())


def test_without_candidate_the_ingest_weights_are_stored(tmp_path):
    parts = tmp_path / "p"
    parts.mkdir()
    (parts / "s.backbone.safetensors").write_bytes(b"w")
    res = pl.qwen4(parts, None, None, tmp_path / "o")
    assert not res["candidate_included"] and (tmp_path / "o" / "ingest__s.backbone.safetensors").exists()
