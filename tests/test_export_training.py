"""Model-independent training records: validated by the engine, never from the development or final seeds, never from protected sentences, equal to what the engine really sends to the router."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import export_training as et  # noqa: E402
from vyvy_core import cases  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core.router import ROUTE_SCHEMA, Assistant  # noqa: E402


def test_the_router_messages_are_exactly_what_the_engine_sends():
    c = cases.generate(1, 3)[0]
    seen = []

    def fn(messages, schema):
        if schema is ROUTE_SCHEMA:
            seen.append(messages)
        return json.dumps({"tool": "none"})

    a = Assistant(Scripted(fn), c.fixture, __import__("vyvy_core.auth", fromlist=["Policy"]).Policy({"buero": {"calendar.read"}}, c.fixture.owner_of), today=lambda: cases.TODAY)
    a.ask(cases.ANNA, c.utterance, c.catalog)
    assert seen and et.route_messages(c.utterance, c.catalog) == seen[0]


def test_the_development_and_the_final_seed_are_refused(tmp_path):
    for seed in (1, 2):
        with pytest.raises(SystemExit):
            et.export(["clean"], 2, seed, tmp_path / "x.jsonl")


def test_every_record_is_validated_carries_the_route_and_no_sentence_of_the_development_seed(tmp_path):
    out = tmp_path / "t.jsonl"
    res = et.export(["clean", "dach"], 3, 3, out)
    recs = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert res["records"] == len(recs) > 20 and res["format"] == "vyvy-sft-v1" and len(res["sha256"]) == 64
    assert all(r["messages"][0]["role"] == "system" and r["messages"][1]["role"] == "user" and r["target"].get("tool") and r["validated_by"] for r in recs)
    dev = {c.utterance for c in cases.generate(3, 1)}
    assert not any(r["messages"][1]["content"] in dev for r in recs)  # the development seed is not training data
    assert res["dropped"]["protected"] == 0 and res["dropped"]["same_as_development_or_final"] > 0  # templated sentences repeat across seeds: those are held back


def test_the_capability_inventory_names_only_files_that_exist_and_separates_the_four_places():
    import capability_inventory as ci

    assert ci.check() == []
    md = ci.markdown()
    assert all(p in md for p in ("Engine", "RAG", "Prompt/Schema", "Gewichte")) and "Gewichte" in {r[1] for r in ci.ROWS} and "wandert nicht in eine andere Architektur" in md


def test_the_extraction_records_hold_the_exact_engine_messages_and_only_validated_notes(tmp_path):
    import json as _json

    from vyvy_core.acceptance import TODAY
    from vyvy_core.router import note_extraction_messages

    out = tmp_path / "x.jsonl"
    r = et.export(["clean", "human", "dach"], 6, 3, out, task="extract")
    recs = [_json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert r["records"] == len(recs) > 0 and {x["task"] for x in recs} == {"extract"} and all(x["validated"] and x["id"].endswith("@3") for x in recs)
    assert {x["family"] for x in recs} >= {"A08", "H06", "D04"}
    first = recs[0]
    assert first["messages"] == note_extraction_messages(first["messages"][1]["content"], TODAY) and set(first["target"]) == {"title", "due", "person"} and first["target"]["title"]
    with pytest.raises(SystemExit):  # seeds 1 (development) and 2 (final) stay refused for this task too
        et.export(["clean"], 3, 1, tmp_path / "y.jsonl", task="extract")
