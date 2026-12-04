"""The deterministic training lines: every frame produces rows that fit the output contract and carry their slots verbatim; the committed file covers every intent."""

import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "runner"))

import bench  # noqa: E402
import build_c2_deterministic as gen  # noqa: E402
import train_coverage  # noqa: E402

INTENTS = tuple(bench.grammar_intents(bench.DEFAULT_GRAMMAR.read_text(encoding="utf-8")))


def all_frames():
    extras = gen.extra_frames()
    for intent, make in gen.FAMILIES.items():
        for frame in make() + extras.get(intent, []):
            yield intent, frame
    for frame in gen.correction_frames():
        yield None, frame


def test_every_frame_fits_the_contract_and_keeps_its_slots_in_the_sentence():
    rng = random.Random(1)
    for intent, frame in all_frames():
        for _ in range(40):
            r = frame(rng)
            assert bench.row_fits(r, INTENTS), r
            if intent is not None:
                assert r["intent"] == intent, (intent, r)
            assert r["timeframe"] in (None, "today", "tomorrow", "week")
            low = r["text"].lower()
            for slot in ("entity", "content"):
                if r[slot] is not None:
                    assert r[slot].lower() in low, (slot, r)
            decorated = gen.decorate(r, rng)
            if decorated is not None:  # a changed sentence still holds the slots as they stand in it
                for slot in ("entity", "content"):
                    if decorated[slot] is not None:
                        assert decorated[slot] in decorated["text"]


def test_a_timeframe_is_only_set_when_the_sentence_says_it():
    rng = random.Random(2)
    words = {"today": ("heute", "heut"), "tomorrow": ("morgen",), "week": ("woche", "wuche", "woch")}
    for _intent, frame in all_frames():
        for _ in range(40):
            r = frame(rng)
            if r["timeframe"]:
                assert any(w in r["text"].lower() for w in words[r["timeframe"]]), r


def test_the_committed_file_covers_every_intent_and_is_what_the_sidecar_says():
    path = gen.OUT
    side = json.loads(gen.SIDECAR.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert side["lines"] == len(rows) and side["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert side["teacher"] is None and side["gold"] is False and side["label_source"].startswith("deterministic")
    have = Counter(r["intent"] for r in rows)
    assert all(have[i] >= 30 for i in gen.QUOTAS if i != "unknown")
    assert all(bench.row_fits(r, INTENTS) for r in rows)
    keys = [train_coverage.normalise(r["text"]) for r in rows]
    assert len(keys) == len(set(keys)), "duplicate sentences inflate the count"


def test_with_this_file_the_training_data_passes_the_coverage_gate():
    ok, why = train_coverage.check()
    assert ok, why
