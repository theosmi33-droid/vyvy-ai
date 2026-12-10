"""Consumer-driven contract of the Answer (core/answer.schema.json): what the host application expects from the engine, whatever the model and the runtime behind it. The provider side runs the same checks on the
answers of every suite with a perfect router (no model), so a change of runtime, model or engine code that breaks the shape or the meaning of a status fails here before it reaches the host.

Checked with a small own validator for the subset of JSON Schema the contract uses (required, type, enum, const, not, null, minLength, items, if/then on status): no new dependency."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

SCHEMA = json.loads((ROOT / "core" / "answer.schema.json").read_text(encoding="utf-8"))
TYPES = {"string": str, "object": dict, "array": list, "null": type(None)}


def problems(doc, schema, path="answer") -> list[str]:
    out: list[str] = []
    if "const" in schema and doc != schema["const"]:
        out.append(f"{path}: not {schema['const']!r}")
    if "enum" in schema and doc not in schema["enum"]:
        out.append(f"{path}: {doc!r} not in the contract")
    if "type" in schema and not isinstance(doc, TYPES[schema["type"]]):
        out.append(f"{path}: not a {schema['type']}")
        return out
    if "not" in schema and not problems(doc, schema["not"], path):
        out.append(f"{path}: matches what the contract excludes")
    if "oneOf" in schema and sum(not problems(doc, s, path) for s in schema["oneOf"]) != 1:
        out.append(f"{path}: matches none of the allowed shapes")
    if isinstance(doc, str) and len(doc) < schema.get("minLength", 0):
        out.append(f"{path}: empty")
    if isinstance(doc, dict):
        out += [f"{path}.{k}: missing" for k in schema.get("required", []) if k not in doc]
        for k, sub in schema.get("properties", {}).items():
            if k in doc:
                out += problems(doc[k], sub, f"{path}.{k}")
    if isinstance(doc, list) and "items" in schema:
        for i, x in enumerate(doc):
            out += problems(x, schema["items"], f"{path}[{i}]")
    for rule in schema.get("allOf", []):
        cond = rule["if"]
        if not problems(doc, {"type": "object", **cond}, path):
            out += problems(doc, rule["then"], path)
    return out


def test_the_validator_sees_what_the_contract_forbids():
    ok = {"status": "answered", "text": "Termine heute", "sources": ["Kalender 1"], "proposal": None}
    assert problems(ok, SCHEMA) == []
    assert problems({**ok, "status": "exception"}, SCHEMA)  # a status outside the contract
    assert problems({**ok, "text": ""}, SCHEMA) and problems({k: v for k, v in ok.items() if k != "sources"}, SCHEMA)
    assert problems({**ok, "status": "needs_confirmation"}, SCHEMA)  # a proposal is required with it
    assert problems({**ok, "proposal": {"action": "task.create", "args": {}}}, SCHEMA)  # and forbidden without it
    assert problems({**ok, "status": "needs_confirmation", "proposal": {"action": "task.create", "args": {"title": "x"}}}, SCHEMA) == []


def _turns(cases_list):
    from test_vyvy_cases import perfect_router
    from vyvy_core import cases

    res = cases.run(perfect_router(cases_list), cases_list)
    for cid, runs in res.items():
        for r in runs:
            for t in r["turns"]:
                yield cid, t


def test_every_answer_of_every_suite_keeps_the_contract_and_a_question_back_is_never_an_answer():
    from vyvy_core import cases, cases_dach, cases_dach_variants, cases_human

    seen = 0
    for suite in (cases.generate(3, 1), cases_human.generate(3, 1), cases_dach.generate(2, 1), cases_dach_variants.generate(3, 1)):
        for cid, t in _turns(suite):
            seen += 1
            doc = {"status": t["status"], "text": t["answer"], "sources": t["sources"], "proposal": t["proposal"]}
            assert problems(doc, SCHEMA) == [], (cid, problems(doc, SCHEMA))
            if t["status"] in ("answered", "written", "fallback") and "?" in t["answer"].split("\n")[0][-2:]:
                raise AssertionError(f"{cid}: a question under the status {t['status']}: the host would show it as an answer")
    assert seen > 100



def test_compound_status_maps_the_part_statuses_to_the_contract():
    from vyvy_core.router import compound_status

    assert compound_status(["answered", "written"]) == "answered"
    assert compound_status(["abstained", "abstained"]) == "abstained"  # lab L02-000: a reply made only of questions back
    assert compound_status(["answered", "abstained"]) == "partial" and compound_status(["refused", "abstained"]) == "partial" and compound_status(["unavailable", "answered"]) == "partial"
    assert compound_status([]) == "abstained"


def _compound_turn(monkeypatch, status_fn=None):
    import os

    from vyvy_core import cases, router
    from vyvy_core.cases import Case
    from vyvy_core.data import FixtureData
    from vyvy_core.llm import Scripted

    monkeypatch.setenv("VYVY_COMPACT_ROUTE", "1")
    if status_fn is not None:
        monkeypatch.setattr(router, "compound_status", status_fn)
    utt = "Fasse mir bitte die Mail zusammen und rechne die Tabelle zusammen"
    cat = {"mails": {"m1": "E-Mail von Wolf: Anfrage 1000", "m2": "E-Mail von Schneider: Anfrage 1001"}, "sheets": {"s1": "Liste A, Spalte Betrag", "s2": "Liste B, Spalte Betrag"}}

    def chat(messages, schema):
        low = messages[-1]["content"].lower()
        if isinstance(schema, dict) and "grammar" in schema:
            return "none" if ("mail" in low and "tabelle" in low) else "mail_summary" if "mail" in low else "sheet_sum" if "tabelle" in low else "none"
        return "x"

    assert os.environ["VYVY_COMPACT_ROUTE"] == "1"
    case = Case("X-COMPOUND", "X", utt, FixtureData(), cat, {}, lambda a: (True, ""))
    return cases.run(Scripted(chat), [case])["X-COMPOUND"][0]["turns"][0]


def test_the_compound_path_is_reached_and_a_reply_of_questions_is_abstained(monkeypatch):
    t = _compound_turn(monkeypatch)
    assert t["answer"].count("Zu „") == 2  # the compound branch of the router was taken (two parts, each a question back)
    assert t["status"] == "abstained", t["status"]


def test_the_compound_test_fails_against_the_earlier_behaviour(monkeypatch):
    """Negative control: with the status rule of the earlier code (always answered) the same path yields the status the contract forbids, so the test above can fail."""
    t = _compound_turn(monkeypatch, status_fn=lambda statuses: "answered")
    assert t["answer"].count("Zu „") == 2 and t["status"] == "answered"
    doc = {"status": t["status"], "text": t["answer"], "sources": t["sources"], "proposal": t["proposal"]}
    assert problems(doc, SCHEMA) == [] and "?" in t["answer"]  # the shape is valid, the meaning is not: only the status rule catches it
