import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import quant_manifest as q  # noqa: E402


def test_manifest_has_hashes_sizes_bits_and_provenance(tmp_path):
    f = tmp_path / "m-Q4_K_M.gguf"
    f.write_bytes(b"x" * 1000)
    c = tmp_path / "calib.txt"
    c.write_text("Guten Tag", encoding="utf-8")
    m = q.build([f], source_repo="Qwen/Qwen3.5-4B", source_revision="r" * 40, fork_commit="c" * 40, calibration=c, params=2000)
    e = m["files"][0]
    assert e["bytes"] == 1000 and e["effective_bits_per_weight"] == 4.0 and len(e["sha256"]) == 64
    assert m["source"]["revision"] == "r" * 40 and m["calibration_text_sha256"] == q.sha256_of(c) and "scales" in m["note"]
