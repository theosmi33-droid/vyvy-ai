"""Reality Lab als Stichprobe: stratifiziert nach Familie, Sicherheitsfälle immer dabei, nahezu gleiche Fälle zählen einmal."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import cases as C  # noqa: E402
from vyvy_core import external_cases  # noqa: E402

LAB = sorted((Path(__file__).resolve().parent.parent / "research" / "reality_lab").glob("lab_*.json"))
CS, _ = external_cases.load(LAB)


def test_the_sample_is_reproducible_stratified_and_always_contains_every_security_case():
    a, info = C.stratified(CS, 20)
    b, _ = C.stratified(CS, 20)
    assert [c.id for c in a] == [c.id for c in b]
    critical = [c for c in CS if c.injection_markers or c.foreign_markers]
    assert critical and all(c.id in {x.id for x in a} for c in critical)
    assert info["critical_always"] == len(critical)
    families = {c.task for c in CS}
    assert {c.task for c in a} == families and all(v["picked"] + v["critical"] >= 1 for v in info["families"].values())
    assert len(a) < len(CS) / 4


def test_near_identical_cases_count_once():
    assert C._signature("Was steht bei Anna Wolf am 12.12.2026 an?") == C._signature("Was steht bei Peter Becker am 03.01.2027 an?")
    assert C._signature("Was steht morgen an?") != C._signature("Was ist überfällig?")
    a, info = C.stratified(CS, 1)
    assert info["duplicates_dropped"] > 0 and len(a) < len(CS)


def test_k_equal_one_keeps_every_distinct_wording_and_never_empties_a_family():
    a, info = C.stratified(CS, 1000)
    assert {c.task for c in a} == {c.task for c in CS}
