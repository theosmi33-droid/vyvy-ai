"""The contract 2 sets lock and the quarantine: same pair test as the existing lock; quarantined lines are skipped by counts and loaders; others fail."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "runner"))

import check_c2_sets_leak as c2  # noqa: E402
import quarantine  # noqa: E402
import train_coverage  # noqa: E402


def test_a_near_copy_is_found_a_different_sentence_is_not_and_chunks_agree_with_one_process():
    hold = [{"id": "set:1", "text": "Hak die Aufgabe Zählerstand ablesen ab"}, {"id": "set:2", "text": "Wann habe ich den Termin mit Frau Wallner?"}]
    train = [("a.jsonl:1", "Hak die Aufgabe Zählerstand ablesen ab, bitte"), ("a.jsonl:2", "Lösch die Aufgabe Kasse zählen"), ("a.jsonl:3", "wann habe ich den termin mit frau wallner")]
    one = c2.find(train, hold, 0.8, jobs=1)
    assert sorted(k["train"] + "~" + k["holdout"] for k in one) == ["a.jsonl:1~set:1", "a.jsonl:3~set:2"]
    many = c2.find(train * 700, hold, 0.8, jobs=2)  # large enough to take the chunked path
    assert {k["holdout"] for k in many} == {"set:1", "set:2"}


def test_the_threshold_is_the_one_of_the_existing_lock():
    import check_holdout_leak as lock

    assert c2.THRESHOLD == lock.MAX_SIMILARITY == 0.8


def lines(path: Path, rows: list[str]) -> None:
    path.write_text("".join(json.dumps({"text": t, "intent": "complete_task"}) + "\n" for t in rows), encoding="utf-8")


def setup(tmp_path, monkeypatch):
    data = tmp_path / "data"
    train = data / "train"
    train.mkdir(parents=True)
    (data / "devset_c2_v2.json").write_text(json.dumps({"items": [{"id": "d1", "text": "Hak die Aufgabe Zählerstand ablesen ab"}]}), encoding="utf-8")
    monkeypatch.setattr(c2, "ROOT", tmp_path)
    monkeypatch.setattr(c2.lock, "TRAIN_DIR", train)
    monkeypatch.setattr(quarantine, "PATH", train / "quarantine_c2_sets.json")
    return train


def test_a_line_near_a_set_fails_until_it_is_quarantined_and_a_new_one_fails_again(tmp_path, monkeypatch):
    train = setup(tmp_path, monkeypatch)
    lines(train / "x.jsonl", ["Hak die Aufgabe Zählerstand ablesen ab", "Lösch die Aufgabe Kasse zählen"])
    assert c2.main(["--jobs", "1"]) == 1
    assert c2.main(["--jobs", "1", "--write-quarantine"]) == 0
    doc = json.loads(quarantine.PATH.read_text(encoding="utf-8"))
    assert [(e["file"], e["line"]) for e in doc["lines"]] == [("x.jsonl", 1)] and doc["lines"][0]["sets"] == ["devset_c2_v2.json:d1"]
    assert c2.main(["--jobs", "1"]) == 0
    lines(train / "y.jsonl", ["Hak die Aufgabe Zählerstand ablesen ab!"])
    assert c2.main(["--jobs", "1"]) == 1  # a second line near the same question is not covered by the first entry


def test_a_line_of_a_generated_file_is_never_quarantined(tmp_path, monkeypatch):
    train = setup(tmp_path, monkeypatch)
    lines(train / "vyvy_c2_det_v9.jsonl", ["Hak die Aufgabe Zählerstand ablesen ab"])
    assert c2.main(["--jobs", "1", "--write-quarantine"]) == 1  # the generator has to be fixed instead
    assert json.loads(quarantine.PATH.read_text(encoding="utf-8"))["lines"] == []


def test_quarantined_lines_are_not_counted_and_a_changed_line_stops_the_loaders(tmp_path, monkeypatch):
    train = setup(tmp_path, monkeypatch)
    lines(train / "x.jsonl", ["Hak die Aufgabe Zählerstand ablesen ab", "Lösch die Aufgabe Kasse zählen"])
    assert train_coverage.counts(train, overlay={})["complete_task"] == 2
    c2.main(["--jobs", "1", "--write-quarantine"])
    assert train_coverage.counts(train, overlay={})["complete_task"] == 1
    lines(train / "x.jsonl", ["Etwas ganz anderes jetzt", "Lösch die Aufgabe Kasse zählen"])
    with pytest.raises(SystemExit, match="out of date"):
        train_coverage.counts(train, overlay={})


def test_the_committed_quarantine_matches_the_committed_files():
    q = quarantine.load()
    assert q, "the quarantine of 04.12.2026 is committed"
    for (name, no), sha in q.items():
        row = json.loads((ROOT / "data" / "train" / name).read_text(encoding="utf-8").splitlines()[no - 1])
        assert quarantine.text_sha(row["text"]) == sha, f"{name}:{no}"
    assert not any(name.startswith("vyvy_c2_det_") for name, _ in q)
