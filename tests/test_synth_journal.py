"""The synthesis journal: what a package finished is on disk, a restart carries on without duplicates, a foreign run is set aside, a cut line is ignored."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))

from synth_journal import PACKAGE_REQUESTS, Journal, key_of, packages  # noqa: E402

META = {"round": "r1", "seed": 5, "planned": {"phi-4": 0, "qwen2.5-14b": 100}, "per_request": 12, "min_agree": 0.6}


def cand(text, intent="create_task", teacher="qwen2.5-14b"):
    return {"text": text, "intent": intent, "timeframe": None, "entity": None, "content": None, "stratum": 1, "near": None, "teacher": teacher}


def simulate(journal, requests, upto_package=None, kill_after_candidates=False):
    """Same order as synthesize.py: candidates to disk, check, then the package counts as answered."""
    first = journal.answered_requests("qwen2.5-14b")
    for n, (index, chunk) in enumerate(packages(requests, PACKAGE_REQUESTS, first)):
        if upto_package is not None and n >= upto_package:
            return
        new = journal.add_candidates([cand(f"Satz {i} zu {requests[i]}") for i in range(index, index + len(chunk))])
        if kill_after_candidates and n == upto_package - 1 if upto_package else False:
            return
        journal.add_checked([dict(c, judge=None) for c in new if int(c["text"].split()[1]) % 5], [c for c in new if not int(c["text"].split()[1]) % 5])
        journal.package_done("qwen2.5-14b", index + len(chunk))


def test_a_killed_run_leaves_what_it_finished_and_a_restart_asks_only_the_rest(tmp_path):
    requests = [f"r{i}" for i in range(100)]
    first = Journal(tmp_path, META)
    simulate(first, requests, upto_package=2)  # two packages of 24 answered, then the kernel dies
    assert first.answered_requests("qwen2.5-14b") == 48
    again = Journal(tmp_path, META)  # a new process, same folder
    assert again.resumed and again.answered_requests("qwen2.5-14b") == 48 and len(again.kept) == len(first.kept) > 0
    simulate(again, requests)
    assert again.answered_requests("qwen2.5-14b") == 100
    keys = [key_of(c["text"]) for c in again.candidates]
    assert len(keys) == len(set(keys)) == 100, "each request answered once, no duplicates after the restart"
    assert len(again.kept) + len(again.dropped) == 100 and not again.pending()
    final = again.write_final()
    assert len(final.read_text(encoding="utf-8").splitlines()) == len(again.kept)


def test_candidates_written_but_not_checked_are_checked_after_the_restart(tmp_path):
    j = Journal(tmp_path, META)
    j.add_candidates([cand("Eins"), cand("Zwei")])
    j2 = Journal(tmp_path, META)  # killed between writing and checking; nothing was marked answered
    assert [c["text"] for c in j2.pending()] == ["Eins", "Zwei"] and j2.answered_requests("qwen2.5-14b") == 0
    assert j2.add_candidates([cand("Eins"), cand("Drei")])[0]["text"] == "Drei"  # the repeated sentence is not added again


def test_a_run_with_another_round_or_seed_sets_the_old_files_aside_and_starts_clean(tmp_path):
    j = Journal(tmp_path, META)
    j.add_candidates([cand("Alt")])
    j.package_done("qwen2.5-14b", 24)
    other = Journal(tmp_path, {**META, "seed": 6})
    assert not other.resumed and other.candidates == [] and other.answered_requests("qwen2.5-14b") == 0
    assert any(p.name.startswith("synth_candidates.jsonl.stale-") for p in tmp_path.iterdir())


def test_a_line_cut_off_by_the_kill_is_ignored_and_the_progress_file_is_always_complete_json(tmp_path):
    j = Journal(tmp_path, META)
    j.add_candidates([cand("Ganz")])
    with (tmp_path / "synth_candidates.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"text": "abgeschn')  # the kernel died in the middle of a write
    again = Journal(tmp_path, META)
    assert [c["text"] for c in again.candidates] == ["Ganz"]
    doc = json.loads((tmp_path / "synth_progress.json").read_text(encoding="utf-8"))
    assert doc["schema"] == 1 and doc["meta"] == META and not list(tmp_path.glob("*.tmp"))


def test_packages_start_where_the_last_one_ended():
    reqs = list(range(60))
    assert [i for i, _ in packages(reqs, 24)] == [0, 24, 48]
    assert [(i, len(c)) for i, c in packages(reqs, 24, start=48)] == [(48, 12)]
