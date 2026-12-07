import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import qwen4_metadata as m  # noqa: E402


def test_quant_table_sums_split_files_and_separates_mtp_and_mmproj():
    ls = [{"file": f"Qwen4-35B-A3B-Q4_K_M-0000{i}-of-00003.gguf", "bytes": b} for i, b in ((1, 10), (2, 28), (3, 5))]
    ls += [{"file": "mmproj-Qwen4-35B-A3B-Q8_0.gguf", "bytes": 6}, {"file": "mtp-Qwen4-35B-A3B-Q4_0.gguf", "bytes": 11}, {"file": "README.md", "bytes": 1}]
    t = m.quant_table(ls)
    assert t["text:Q4_K_M"]["bytes"] == 43 and len(t["text:Q4_K_M"]["files"]) == 3
    assert t["mmproj:Q8_0"]["bytes"] == 6 and t["mtp:Q4_0"]["bytes"] == 11 and len(t) == 3
