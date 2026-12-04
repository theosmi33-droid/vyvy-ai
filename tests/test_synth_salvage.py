"""A failed teacher kernel: what its journal files hold becomes an importable folder; nothing there means nothing is invented."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "training"))

import synth_salvage  # noqa: E402
from synth_journal import Journal  # noqa: E402

META = {"round": "2026-12-03-c00", "seed": 9, "planned": {"phi-4": 10, "qwen2.5-14b": 736}, "per_request": 12, "min_agree": 0.6}
TEACHER = {"teacher": "Qwen/Qwen2.5-14B-Instruct", "license": "Apache-2.0"}


def row(text, intent):
    return {"text": text, "intent": intent, "timeframe": None, "entity": None, "content": None, "stratum": 1, "teacher": "qwen2.5-14b"}


def test_the_journal_of_a_cut_off_run_becomes_a_partial_import_folder(tmp_path):
    j = Journal(tmp_path, META)
    cands = [dict(row(f"Satz {i}", "create_task" if i % 2 else "tasks_open"), near=None) for i in range(6)]
    j.add_candidates(cands)
    j.add_checked([row("Satz 1", "create_task"), row("Satz 2", "tasks_open")], [dict(row("Satz 3", "create_task"), judge="unknown", agree=0.2, near=None)])
    j.package_done("qwen2.5-14b", 24)
    with (tmp_path / "synth_kept.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"text": "cut')  # the run ended in the middle of a write
    m = synth_salvage.salvage(tmp_path, "ab" * 32, TEACHER)
    assert m and m["partial"] is True and m["kept"] == 2 and m["requests_answered"] == 24 and m["requests"] == 746
    assert m["round"] == "2026-12-03-c00" and m["per_intent"] == {"create_task": 1, "tasks_open": 1}
    assert len((tmp_path / "synth.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    assert json.loads((tmp_path / "synth_manifest.json").read_text(encoding="utf-8"))["script_sha256"] == "ab" * 32


def test_no_journal_or_no_kept_sentence_gives_nothing_to_import(tmp_path):
    assert synth_salvage.salvage(tmp_path, "x", TEACHER) is None
    Journal(tmp_path, META)  # a progress file without a kept sentence
    assert synth_salvage.salvage(tmp_path, "x", TEACHER) is None
    assert not (tmp_path / "synth.jsonl").exists()
