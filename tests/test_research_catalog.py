"""The research catalogs are consistent, and the validator refuses the dishonest cases."""

from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import research_catalog as rc  # noqa: E402


def test_the_committed_catalogs_are_consistent() -> None:
    assert rc.problems() == []


def mutated(tmp_path: Path, name: str, change) -> list[str]:
    for f in ("techniques.json", "experiments.json", "models.json"):
        shutil.copy(rc.CATALOG / f, tmp_path / f)
    data = json.loads((tmp_path / name).read_text(encoding="utf-8"))
    change(data)
    (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")
    return rc.problems(tmp_path)


def test_a_result_state_needs_a_result(tmp_path: Path) -> None:
    def change(d):
        t = next(t for t in d["techniques"] if t["state"] == "not_tested")
        t["state"] = "tested_improved"

    assert any("without result_ref" in p for p in mutated(tmp_path, "techniques.json", change))


def test_blocked_needs_a_reason(tmp_path: Path) -> None:
    def change(d):
        t = next(t for t in d["techniques"] if t["state"] == "not_tested")
        t["state"], t["note"] = "blocked", ""

    assert any("without a reason" in p for p in mutated(tmp_path, "techniques.json", change))


def test_an_experiment_cannot_start_without_a_commit_or_on_an_unverified_licence(tmp_path: Path) -> None:
    def change(d):
        x = next(x for x in d["experiments"] if x["licence_status"] == "unverified")
        x["state"], x["result_ref"] = "tested_no_gain", "research/results/x.json"

    found = mutated(tmp_path, "experiments.json", change)
    assert any("without code_commit" in p for p in found)
    assert any("licence is unverified" in p for p in found)


def test_references_must_exist(tmp_path: Path) -> None:
    def change(d):
        d["experiments"][0]["depends_on"] = ["EXP-999"]
        d["experiments"][1]["techniques"] = ["no.such.technique"]
        d["experiments"][2]["reference_model"] = "no-such-model"
        d["experiments"].append(copy.deepcopy(d["experiments"][3]))

    found = mutated(tmp_path, "experiments.json", change)
    assert any("depends_on unknown" in p for p in found)
    assert any("unknown technique" in p for p in found)
    assert any("not in models.json" in p for p in found)
    assert any("id twice" in p for p in found)


def test_a_checked_licence_names_its_source(tmp_path: Path) -> None:
    def change(d):
        next(m for m in d["models"] if m["licence"]["status"] == "unverified")["licence"]["status"] = "verified_commercial_ok"

    assert any("needs source and checked_on" in p for p in mutated(tmp_path, "models.json", change))
