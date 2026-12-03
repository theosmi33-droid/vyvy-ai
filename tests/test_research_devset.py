"""research_devset.select: stratified, deterministic, never an acceptance sentence."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import research_devset as rd  # noqa: E402


class Model:
    """Stands in for the sentence model: 'near' when the text contains the word 'nahe'."""

    def __init__(self) -> None:
        self.added: list[str] = []

    def near(self, text: str):
        return "semantic_training" if "nahe" in text else None

    def add(self, kind: str, texts: list[str]) -> None:
        self.added += texts


def reserve() -> list[dict]:
    rows = []
    for intent in ("tasks_open", "unknown"):
        for n in range(30):
            rows.append({"text": f"{intent} Satz {n}", "expected_intent": intent, "origin": "round 1"})
        rows.append({"text": f"{intent} nahe Satz", "expected_intent": intent, "origin": "round 1"})
    return rows


def test_quota_per_intent_and_exclusions() -> None:
    used = {"tasks_open satz 3", "tasks_open satz 4"}
    model = Model()
    kept, report = rd.select(reserve(), used, model, 5, 12, "s", ["tasks_open", "unknown"])
    counts = {i: sum(1 for r in kept if r["expected_intent"] == i) for i in ("tasks_open", "unknown")}
    assert counts == {"tasks_open": 5, "unknown": 12}
    assert not any(r["text"].lower() in used for r in kept)
    assert not any("nahe" in r["text"] for r in kept)
    assert report["short_per_intent"] == {} and report["drops"]["used_in_acceptance_sets"] == 2
    assert len(model.added) == 17, "every taken sentence is remembered, so later ones are checked against it"


def test_the_draw_is_deterministic_and_the_seed_matters() -> None:
    a, _ = rd.select(reserve(), set(), Model(), 5, 5, "s", ["tasks_open"])
    b, _ = rd.select(reserve(), set(), Model(), 5, 5, "s", ["tasks_open"])
    c, _ = rd.select(reserve(), set(), Model(), 5, 5, "other", ["tasks_open"])
    assert [r["text"] for r in a] == [r["text"] for r in b]
    assert [r["text"] for r in a] != [r["text"] for r in c]


def test_a_short_intent_is_reported() -> None:
    kept, report = rd.select(reserve()[:10], set(), Model(), 20, 20, "s", ["tasks_open", "unknown"])
    assert report["short_per_intent"]["tasks_open"] == 10 and report["short_per_intent"]["unknown"] == 20
    assert len(kept) == 10


def test_allow_short_writes_the_set_and_exits_zero(tmp_path, monkeypatch) -> None:
    import json

    class Fake:
        def __init__(self, *_a, **_k) -> None: ...
        def near(self, _t): return None
        def add(self, _k, _t) -> None: ...

    import holdout_build as hb

    monkeypatch.setattr(hb, "Semantic", Fake)
    monkeypatch.setattr(hb, "known_sentences", lambda: {})
    out, rep = tmp_path / "dev.json", tmp_path / "rep.json"
    assert rd.main(["--out", str(out), "--report", str(rep), "--per-intent", "4000", "--per-unknown", "4000"]) == 3
    assert rd.main(["--out", str(out), "--report", str(rep), "--per-intent", "4000", "--per-unknown", "4000", "--allow-short"]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["complete"] is False
    assert json.loads(rep.read_text(encoding="utf-8"))["short_per_intent"]
