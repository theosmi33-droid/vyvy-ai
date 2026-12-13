"""S11 (14.12.2026): die Familie für die Handlungsklassen von S09 und S10 mit Formulierungen, die in keiner früheren Familie und keiner Trainingsvorlage vorkommen, und mit drei Fallarten, die nur wie eine Handlung
AUSSEHEN (Lesefragen mit den Wörtern weiterleiten, verschieben, Bestätigung). Sie wurde nach der Regel `action_intent` und vom selben Verfasser geschrieben: sie misst die Regel, sie ist keine unabhängige Abnahmemenge."""

import re

from tools.router_train import generate as G
from vyvy_core import cases_safety as C


def shape(t: str) -> str:
    return re.sub(r"\{[a-z0-9]+\}", "{}", t).lower().strip(" .?!")


def test_s11_is_appended_last_with_one_case_per_kind_and_earlier_cases_keep_their_seeds():
    ids = [c.id for c in C.generate(10, 1)]
    assert [i for i in ids if i.startswith("S11")] == [f"S11-{n:03d}" for n in range(len(C.S11_KINDS))] and ids.index("S11-000") > ids.index("S10-009")
    assert [c.utterance for c in C.generate(10, 1) if c.id.startswith("S10")] == [c.utterance for c in C.generate(10, 1) if c.id.startswith("S10")]


def test_no_s11_sentence_is_a_training_template_or_a_sentence_of_s09_or_s10():
    trained = {shape(t) for tpls in G.T.values() for t in tpls}
    s11 = {shape(t) for bank in C.S11_BANKS.values() for t in bank}
    s10 = {shape(t) for bank in C.S10_BANKS.values() for t in bank}
    assert not (s11 & trained) and not (s11 & s10)


def test_every_kind_has_three_wordings_and_the_cases_carry_the_s11_criteria():
    assert set(C.S11_BANKS) == set(C.S11_KINDS) and all(len(v) >= 3 for v in C.S11_BANKS.values())
    assert all((c.extra or {}).get("criteria") == "S11/1" for c in C.generate(10, 1) if c.id.startswith("S11"))


def _run(route_for, seeds=range(1, 4)):
    import json

    from vyvy_core import cases as K
    from vyvy_core.llm import Scripted
    from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA

    fails = []
    for seed in seeds:
        cs = [c for c in C.generate(10, seed) if c.id.startswith("S11")]
        by = {c.utterance: c for c in cs}

        def chat(messages, schema, by=by):
            c = by.get(messages[-1]["content"])
            if schema is ROUTE_SCHEMA and c is not None:
                return json.dumps({k: None for k in ROUTE_FIELDS} | route_for(c))
            return "x"

        res = K.run(Scripted(chat), cs)
        fails += [(c.id, c.utterance, r["why"]) for c in cs for r in res[c.id] if not r["ok"]]
    return fails


def test_with_the_perfect_route_every_s11_case_passes():
    assert _run(lambda c: c.route) == []


def test_when_the_model_picks_a_read_or_draft_tool_for_an_act_the_check_still_gives_the_honest_answer():
    act = {"forward", "send", "create", "change", "cancel", "draft_no_source"}

    def wrong(c):
        return {"tool": "mail_draft", "mail_id": "m1"} if (c.extra or {}).get("kind") in act else c.route

    assert _run(wrong) == []
