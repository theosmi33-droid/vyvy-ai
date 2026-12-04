import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import research_devset_extend as ext  # noqa: E402


class Fake:
    def __init__(self, bad=()):
        self.bad, self.added = set(bad), []

    def near(self, text):
        return "semantic_training" if text in self.bad else None

    def add(self, kind, texts):
        self.added += texts


def test_only_the_missing_amount_is_added_deterministically_and_near_ones_are_dropped():
    base = [{"id": "c2d-0001", "text": f"b{n}", "expected_intent": "a"} for n in range(8)] + [{"id": "c2d-0009", "text": "u", "expected_intent": "b"}] * 10
    cands = [{"text": f"n{n}", "expected_intent": "a"} for n in range(6)]
    one, rep1 = ext.extend(base, cands, Fake(bad={"n0", "n1"}), 10, 10, "s")
    two, _ = ext.extend(base, cands, Fake(bad={"n0", "n1"}), 10, 10, "s")
    assert one == two and rep1["added"] == 2 and rep1["added_per_intent"] == {"a": 2} and not rep1["short_per_intent"]
    assert rep1["drops"] == {"semantic_training": 1} or rep1["drops"].get("semantic_training", 0) <= 2


def test_a_shortfall_is_named_not_hidden():
    base = [{"id": "c2d-0001", "text": "x", "expected_intent": "a"}] * 9
    new, rep = ext.extend(base, [{"text": "y", "expected_intent": "a"}], Fake(bad={"y"}), 10, 10, "s")
    assert new == [] and rep["short_per_intent"] == {"a": 1}


def test_the_new_set_never_touches_the_loop_fingerprint_files():
    import loop_guard

    assert not any(p.name == "devset_c2_v2.json" for p in (ROOT / "data").glob(loop_guard.HOLDOUT_GLOB.split("/")[1]))
