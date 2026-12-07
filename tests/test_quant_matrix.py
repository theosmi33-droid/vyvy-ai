import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import quant_matrix as qm  # noqa: E402

ART = Path(__file__).resolve().parent.parent / "research" / "results" / "quant-47809499637"


def test_matrix_reproduces_the_verdicts_of_run_47809499637_with_the_unchanged_gate():
    rows = {r["variant"]: r for r in qm.build(ART)}
    assert {k: rows[k]["gate"] for k in ("Q8_0", "Q6_K", "Q5_K_M", "Q4_K_M-mixed", "Q4_K_M", "Q4_K_M-noimatrix", "Q3_K_M", "Q2_K")} == {
        "Q8_0": "safe", "Q6_K": "safe", "Q5_K_M": "usable", "Q4_K_M-mixed": "usable", "Q4_K_M": "usable", "Q4_K_M-noimatrix": "rejected", "Q3_K_M": "rejected", "Q2_K": "rejected"}
    assert rows["Q4_K_M"]["p99_kld"] is not None and rows["Q4_K_M"]["kld_se"] > 0  # tail values and the uncertainty are carried, not dropped


def test_markdown_has_one_row_per_variant_and_marks_missing_values():
    text = qm.markdown(qm.build(ART))
    assert text.count("\n") == 2 + 9 and "F16-Referenz" in text and "| Q6_K | safe |" in text
