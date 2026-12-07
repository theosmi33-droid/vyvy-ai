import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import quant_gate as g  # noqa: E402

LOG = """
====== Perplexity statistics ======
Mean PPL(Q)                   :   8.123456 ±   0.1
Mean PPL(base)                :   8.000000 ±   0.1
Mean PPL(Q)/PPL(base)         :   1.015432 ±   0.001
====== KL divergence statistics ======
Mean    KLD:   0.012345 ±   0.000100
Maximum KLD:   4.100000
====== Token probability statistics ======
Mean    Δp: -0.012 ± 0.003 %
RMS Δp    :  3.456 ± 0.090 %
Same top p: 96.250 ± 0.100 %
"""


def test_parse_and_verdicts():
    k = g.parse_kld(LOG)
    assert k["mean_kld"] == 0.012345 and k["same_top"] == 0.9625 and k["max_kld"] == 4.1
    assert g.verdict(k, 0.605, 0.600)["verdict"] == "safe"  # +0.8 % bits per character
    assert g.verdict({**k, "mean_kld": 0.04, "same_top": 0.93}, 0.62, 0.60)["verdict"] == "usable"
    assert g.verdict({**k, "mean_kld": 0.3}, 0.605, 0.6)["verdict"] == "rejected"
    assert g.verdict({**k, "same_top": 0.80}, 0.605, 0.6)["verdict"] == "rejected"


def test_missing_values_are_not_guessed():
    assert g.verdict({"mean_kld": None, "same_top": 0.99}, 0.6, 0.6)["verdict"] == "not_assessable"
    assert g.verdict(g.parse_kld(LOG))["verdict"] == "not_assessable"  # no bits-per-character values given
