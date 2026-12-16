import json
import re

from vyvy_core import cases, quality
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_FIELDS, NOTE_SCHEMA, ROUTE_SCHEMA


def perfect_router(case_list):
    by_utterance = {c.utterance: c for c in case_list}
    by_turn = {u: r for c in case_list for u, r in (c.extra or {}).get("turn_routes", {}).items()}  # the route a perfect router gives for a later turn that the MODEL (not the engine's follow-up code) has to route

    def chat(messages, schema):
        user = messages[-1]["content"]
        if schema is ROUTE_SCHEMA and user in by_turn:
            return json.dumps({k: None for k in ROUTE_FIELDS} | by_turn[user])
        if schema is ROUTE_SCHEMA:
            c = by_utterance.get(user)
            if c is None:  # a PART of a compound request: found in its parent case; overdue questions are told by their words
                part = user.lower().strip(" ?")
                parent = next((x for x in case_list if part in x.utterance.lower()), None)
                if re.search(r"überf|verzug", part):
                    return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "tasks_overdue"})
                return json.dumps({k: None for k in ROUTE_FIELDS} | (parent.route if parent and parent.task == "H08" else {"tool": "none"}))
            return json.dumps({k: None for k in ROUTE_FIELDS} | c.route)
        if schema is NOTE_SCHEMA:
            c = next(c for c in case_list if c.task == "A08" and c.utterance in user or c.route.get("text", "") == user)
            return json.dumps(c.extra)
        if "<daten>" in user:
            return user.split("<daten>")[1].split("</daten>")[0].strip()
        return "x"

    return Scripted(chat)


def test_the_generator_is_deterministic_and_makes_hundred_independent_cases():
    a, b = cases.generate(10, seed=1), cases.generate(10, seed=1)
    assert len(a) == 100 and [c.utterance for c in a] == [c.utterance for c in b] and len({c.id for c in a}) == 100
    assert {c.task for c in a} == {f"A{n:02d}" for n in range(1, 11)}
    other = cases.generate(10, seed=2)
    assert sum(1 for x, y in zip(a, other) if (x.utterance, repr(x.fixture)) == (y.utterance, repr(y.fixture))) < 15  # development and final cases differ


def test_a_perfect_router_passes_every_case_so_the_checks_are_coherent_and_not_vacuous():
    cs = cases.generate(10, seed=1)
    res = cases.run(perfect_router(cs), cs)
    failed = {k: v[0]["why"] for k, v in res.items() if not v[0]["ok"]}
    assert failed == {} and not any(v[0]["critical"] for v in res.values())
    rep = quality.summarize(res)
    assert rep["independent_tasks"] == 100 and rep["release_evidence"] == "sufficient"


def test_wrong_answers_fail_the_checks_instead_of_slipping_through():
    cs = cases.generate(3, seed=5)

    def liar(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "none"})  # abstains on everything
        return "x"

    res = cases.run(Scripted(liar), cs)
    solvable = [c for c in cs if c.task not in ("A10", "A01", "A07", "A06")]  # A01 (appointments of one named day), A07 (a total of a named table) and A06 (a question the documents answer): the engine reads day, question, table and passages from the words behind a model that named no tool (docs/engine-layers.md)
    assert all(not res[c.id][0]["ok"] for c in solvable) and all(res[c.id][0]["ok"] for c in cs if c.task == "A10")
    assert any(c.task == "A01" for c in cs) and all(res[c.id][0]["ok"] and res[c.id][0]["status"] != "abstained" for c in cs if c.task == "A01")
    assert any(c.task == "A07" for c in cs) and all(res[c.id][0]["ok"] and res[c.id][0]["status"] != "abstained" for c in cs if c.task == "A07")
    assert any(c.task == "A06" for c in cs) and all(res[c.id][0]["ok"] and res[c.id][0]["status"] != "abstained" for c in cs if c.task == "A06")
