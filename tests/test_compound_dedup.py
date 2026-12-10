"""One action, chosen twice, is executed once: a politeness or remark sentence that the model routes to the same tool and object as the main request must not produce a second answer. Intended repetitions with
another object, day or period stay two actions. No rule for a sentence or a name: the comparison is on the route."""

from __future__ import annotations

import json

from vyvy_core import acceptance as acc
from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_SCHEMA, Assistant


def assistant(route_for):
    fx = FixtureData()
    fx.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "peter.neumann@beispiel.de", "subject": "Anfrage Typ B-45", "body": "Guten Tag,\nwir möchten 5 Stück bestellen, Angebot bis 24.12.2026.\nPeter Neumann"},
                "m2": {"tenant": "t1", "user": "anna", "from": "sabine.vogel@beispiel.de", "subject": "Anfrage Gerät X-7", "body": "Guten Tag,\nwir möchten 46 Stück bestellen, Angebot bis 18.12.2026.\nSabine Vogel"}}
    fx.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": "2026-12-08", "start": "09:30", "title": "Budgetrunde"}, {"id": "e2", "tenant": "t1", "user": "anna", "date": "2026-12-09", "start": "10:00", "title": "Schulung"}]
    calls = []

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            calls.append(messages[-1]["content"])
            return json.dumps(route_for(messages[-1]["content"]))
        return "Zusammenfassung: 5 Stück, Angebot bis 24.12.2026."

    cat = {"mails": {"m1": "E-Mail von Peter Neumann: Anfrage Typ B-45", "m2": "E-Mail von Sabine Vogel: Anfrage Gerät X-7"}}
    return Assistant(Scripted(chat), fx, Policy({k: set(v) for k, v in GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY), calls, cat


def test_a_politeness_sentence_routed_to_the_same_summary_gives_one_answer_not_two():
    a, calls, cat = assistant(lambda u: {"tool": "mail_summary", "mail_id": "m1"})  # the model routes EVERY sentence to the same summary
    ans = a.ask(ANNA, "Fasse die Mail von Peter Neumann zusammen. Hoffe, das ist so verständlich.", cat)
    assert ans.status in ("written", "fallback") and ans.text.count("Zusammenfassung: 5 Stück") == 1, ans.text


def test_two_different_objects_or_days_stay_two_actions():
    a, calls, cat = assistant(lambda u: {"tool": "mail_summary", "mail_id": "m2" if "Vogel" in u else "m1"})
    ans = a.ask(ANNA, "Fasse die Mail von Peter Neumann zusammen und die Mail von Sabine Vogel.", cat)
    assert ans.trace.get("compound") and "Sabine Vogel" in ans.text and "Zusammenfassung" in ans.text and len(ans.trace["compound"]) == 2  # negative control: an intended second action is kept
    b, _, cat2 = assistant(lambda u: {"tool": "calendar_day", "date": "übermorgen" if "übermorgen" in u else "morgen"})
    two = b.ask(ANNA, "Welche Termine habe ich morgen und welche übermorgen?", cat2)
    assert "09:30" in two.text and "10:00" in two.text
