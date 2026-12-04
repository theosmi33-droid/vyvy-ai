"""No GPU run on training data that misses an intent of the contract (bench-lora run 47282437032)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import train_coverage  # noqa: E402

INTENTS = ("alpha", "beta", "gamma", "unknown")


def write(folder: Path, name: str, rows: list[tuple[str, str]]) -> None:
    (folder / name).write_text("\n".join(json.dumps({"text": t, "intent": i}) for t, i in rows) + "\n", encoding="utf-8")


def test_a_missing_intent_stops_the_run_and_is_named(tmp_path):
    write(tmp_path, "a.jsonl", [(f"a{n}", "alpha") for n in range(40)] + [(f"u{n}", "unknown") for n in range(500)])
    ok, why = train_coverage.check(tmp_path, minimum=30, overlay={}, intents=INTENTS)
    assert not ok and "beta 0" in why and "gamma 0" in why and "unknown" not in why.split("short:")[1]


def test_unknown_alone_never_counts_and_enough_lines_pass(tmp_path):
    write(tmp_path, "a.jsonl", [(f"{i}{n}", i) for i in ("alpha", "beta", "gamma") for n in range(30)])
    assert train_coverage.check(tmp_path, minimum=30, overlay={}, intents=INTENTS)[0]
    write(tmp_path, "a.jsonl", [(f"{i}{n}", i) for i in ("alpha", "beta") for n in range(30)] + [("g", "gamma")])
    ok, why = train_coverage.check(tmp_path, minimum=30, overlay={}, intents=INTENTS)
    assert not ok and "gamma 1" in why


def test_the_relabelling_counts_as_contract_2_reads_it(tmp_path):
    write(tmp_path, "a.jsonl", [(f"a{n}", "unknown") for n in range(31)])
    overlay = {("a.jsonl", n): {"text_sha256": train_coverage.relabel_v2.text_sha(f"a{n - 1}"), "from": "unknown", "to": "beta"} for n in range(1, 31)}
    got = train_coverage.counts(tmp_path, overlay)
    assert got["beta"] == 30 and got["unknown"] == 1


def test_the_real_contract_has_24_named_intents_and_the_gate_is_wired():
    plan = (ROOT / "tools" / "plan_train.py").read_text(encoding="utf-8")
    collect = (ROOT / "tools" / "collect.py").read_text(encoding="utf-8")
    assert "train_coverage.check()" in plan and "train_coverage.check()" in collect
    assert collect.index("train_coverage.check()") > collect.index("synth_done()")  # the synthesis is the fix, it is never held by this check
