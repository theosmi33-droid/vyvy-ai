"""The contract 2 sets lock: same pair test as the existing lock, baseline pairs are reported and tolerated, new pairs fail."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_c2_sets_leak as c2  # noqa: E402


def test_a_near_copy_is_found_a_different_sentence_is_not_and_chunks_agree_with_one_process():
    hold = [{"id": "set:1", "text": "Hak die Aufgabe Zählerstand ablesen ab"}, {"id": "set:2", "text": "Wann habe ich den Termin mit Frau Wallner?"}]
    train = [("a.jsonl:1", "Hak die Aufgabe Zählerstand ablesen ab, bitte"), ("a.jsonl:2", "Lösch die Aufgabe Kasse zählen"), ("a.jsonl:3", "wann habe ich den termin mit frau wallner")]
    one = c2.find(train, hold, 0.8, jobs=1)
    assert sorted(c2.pair_key(k) for k in one) == ["a.jsonl:1~set:1", "a.jsonl:3~set:2"]
    many = c2.find(train * 700, hold, 0.8, jobs=2)  # large enough to take the chunked path
    assert {c2.pair_key(k) for k in many} == {c2.pair_key(k) for k in one} | {"a.jsonl:1~set:1", "a.jsonl:3~set:2"}


def test_the_threshold_is_the_one_of_the_existing_lock():
    import check_holdout_leak as lock

    assert c2.THRESHOLD == lock.MAX_SIMILARITY == 0.8


def test_only_pairs_outside_the_baseline_fail(tmp_path, monkeypatch):
    hold = tmp_path / "devset_c2_v2.json"
    hold.write_text(json.dumps({"items": [{"id": "d1", "text": "Hak die Aufgabe Zählerstand ablesen ab"}]}), encoding="utf-8")
    train = tmp_path / "train"
    train.mkdir()
    (train / "x.jsonl").write_text(json.dumps({"text": "Hak die Aufgabe Zählerstand ablesen ab", "intent": "complete_task"}) + "\n", encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir()
    (data / "devset_c2_v2.json").write_text(hold.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(c2, "ROOT", tmp_path)
    monkeypatch.setattr(c2, "BASELINE", data / "baseline.json")
    monkeypatch.setattr(c2.lock, "TRAIN_DIR", train)
    assert c2.main(["--jobs", "1"]) == 1  # no baseline: the pair is new
    assert c2.main(["--jobs", "1", "--write-baseline"]) == 0
    assert c2.main(["--jobs", "1"]) == 0  # known now, still reported, no longer failing
    (train / "x.jsonl").write_text((train / "x.jsonl").read_text(encoding="utf-8") + json.dumps({"text": "Hak die Aufgabe Zählerstand ablesen ab!", "intent": "complete_task"}) + "\n", encoding="utf-8")
    assert c2.main(["--jobs", "1"]) == 1  # a second line close to the same question is a new pair
