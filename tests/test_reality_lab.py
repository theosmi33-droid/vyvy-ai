"""Reality Lab (tools/reality_lab.py): Umfang, Format, Wiederholbarkeit und Lösbarkeit der Erwartungen mit idealen Routen.

Ein Fall, der mit idealen Routen scheitert, ist entweder ein Testdatenfehler oder eine Lücke der Engine; die bekannten Lücken stehen in KNOWN_GAPS und werden nicht versteckt.
"""

import contextlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import oracle_run  # noqa: E402
import reality_lab as rl  # noqa: E402

from vyvy_core import external_cases as E  # noqa: E402
from vyvy_core import tools as T  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted((ROOT / "research" / "reality_lab").glob("lab_*.json"))
KNOWN_GAPS = {"parallel_zwei_anliegen"}  # Aufzählung ohne „und“ („Termine morgen, überfällige Aufgaben“): nur das Modell kann sie zerlegen, gemessen mit VYVY_PARTS


def _cases():
    return [c for f in FILES for c in json.loads(f.read_text(encoding="utf-8"))["cases"]]


def test_the_lab_has_at_least_1100_valid_distinct_cases_in_many_families():
    cs = _cases()
    assert len(cs) >= 1100 and len({c["id"] for c in cs}) == len(cs)
    assert len({c["family"] for c in cs}) >= 25 and sum(len(c["turns"]) for c in cs) >= 1600
    assert all(E.validate(json.loads(f.read_text(encoding="utf-8"))) == [] for f in FILES)
    assert all(c["provenance"] == "generated" and c["source_concept"] for c in cs)  # no case is passed off as human-written
    assert len({t["user"] for c in cs for t in c["turns"][:1]}) > 750  # varied wording, not copies


def test_the_files_are_what_the_generator_builds_with_seed_one():
    built = rl.build(1, 45)
    for group, doc in built.items():
        assert json.loads((ROOT / "research" / "reality_lab" / f"lab_{group}.json").read_text(encoding="utf-8")) == json.loads(json.dumps(doc, ensure_ascii=False))


def test_every_expectation_is_solvable_with_ideal_routes_except_the_named_gap(tmp_path):
    cs = _cases()
    labels = tmp_path / "labels.jsonl"
    labels.write_text("\n".join(json.dumps({"id": c["id"], "turns": [t["ideal"] for t in c["turns"]]}, ensure_ascii=False) for c in cs) + "\n", encoding="utf-8")
    out = tmp_path / "out.json"
    with contextlib.redirect_stdout(io.StringIO()):
        oracle_run.main(["--repo", str(ROOT), "--labels", str(labels), "--files", *map(str, FILES), "--out", str(out)])
    res = json.loads(out.read_text(encoding="utf-8"))
    fam = {c["id"]: c["family"] for c in cs}
    failed = {k: fam[k] for k, v in res.items() if not all(t["ok"] for t in v)}
    assert {f for f in failed.values()} <= KNOWN_GAPS, {k: f for k, f in failed.items() if f not in KNOWN_GAPS}


def test_two_names_that_differ_inside_are_two_names_but_an_inflection_is_the_same_word():
    assert not T._word_match("brandl", "brandt")
    assert T._word_match("koch", "koch") and T._word_match("urlaubsantrage", "urlaubsantrag") and T._word_match("fluchtwege", "fluchtwegplane")
    assert T._word_match("zahlungsbedingungen", "zahlung")
