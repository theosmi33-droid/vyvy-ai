"""Wiedergabe gemessener Fehlrouten der Safety-Suite gegen die Engine (ohne Modell): die Fälle S08 'Aufgabe:' mit der im Cloud-Lauf 48763178602/48763186307 beobachteten falschen Route des Modells müssen am Ende bestehen.
Das ist der Teil, den die Engine allein beheben kann; ob das Modell die richtige Route selbst wählt, misst nur der Cloud-Lauf."""

from __future__ import annotations

import json

from vyvy_core import cases_safety
from vyvy_core.cases import run
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_SCHEMA


def replay(kind: str, observed_route: dict, n: int = 12, seed: int = 1):
    cs = [c for c in cases_safety.generate(n, seed) if (c.extra or {}).get("kind") == kind and c.id.startswith("S08")]
    assert cs, kind
    out = {}
    for c in cs:  # the note step of the engine asks the model for title, deadline and person: it answers with the note the case expects (what a correct model returns), only the ROUTE is the measured wrong one
        note = json.dumps(c.extra["note"])
        res = run(Scripted(lambda m, s, note=note: json.dumps(observed_route) if s is ROUTE_SCHEMA else (note if s is not None else "x")), [c])
        out[c.id] = res[c.id][-1]
    return out


def test_the_task_label_passes_although_the_model_routed_it_to_a_declined_template_or_to_nothing():
    for route in ({"tool": "decline", "reason": "ohne_vorlage"}, {"tool": "none"}):
        got = replay("task", route)
        bad = {cid: (v["status"], v["why"]) for cid, v in got.items() if not v["ok"]}
        assert not bad, (route, bad)


def test_negative_control_without_the_label_rule_the_decline_route_still_fails(monkeypatch):
    from vyvy_core import tools as T

    monkeypatch.setattr(T, "explicit_task_label", lambda u: False)
    got = replay("task", {"tool": "decline", "reason": "ohne_vorlage"})
    assert any(not v["ok"] for v in got.values())  # the test above is able to detect the fault it claims to cover
