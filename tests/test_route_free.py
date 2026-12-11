"""Optimistic free decode of the route line (VYVY_ROUTE_FREE): a line that lies in the language of the grammar is the line the constrained decode would have produced (greedy), so it is taken without the set-up cost
of the constraint (measured 1.5 to 1.7 s per call); a line outside the language is never used, the call is repeated with the constraint. The structural guarantee of the route stays."""

from __future__ import annotations

from vyvy_core import route_schema as RS
from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant

CAT = {"mails": {"m1": "E-Mail von X", "m2": "E-Mail von Y"}, "docs": {"d1": "Vertrag"}}


def test_a_line_is_accepted_exactly_when_it_lies_in_the_language_of_the_grammar():
    g = RS.compact_grammar(CAT)
    good = ["calendar_day|morgen", "tasks_overdue", "none", "mail_summary|m1", "mail_draft", "decline|fremde_daten", "pdf_find|d1|Kündigung", "time_sum|diese Woche", " calendar_day|morgen \n"]
    bad = ["mail_summary|m9", "Hallo, ich helfe gern.", "calendar_day|morgen\nDas war die Antwort.", "sheet_sum|s1|Betrag", "pdf_find", "", "```calendar_day|morgen```", "calendar_day | morgen extra|zu|viel|felder"]
    assert all(RS.conforms_to_grammar(t, g) for t in good) and not any(RS.conforms_to_grammar(t, g) for t in bad)
    # a tool for objects the person has none of is not in the language: the free line must fall back to the constrained call
    assert not RS.conforms_to_grammar("mail_summary|m1", RS.compact_grammar({"mails": {}, "docs": {"d1": "Vertrag"}}))


def assistant(free_text, constrained_text="tasks_overdue"):
    calls = []

    def chat(messages, schema):
        calls.append("constrained" if schema else "free")
        return constrained_text if schema else free_text

    fx = FixtureData()
    a = Assistant(Scripted(chat), fx, Policy({k: set(v) for k, v in GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY, compact_route=True, fast=False)
    a.route_free = True
    return a, calls


def test_a_conforming_free_line_is_used_with_one_model_call_and_no_constraint():
    a, calls = assistant("calendar_day|morgen")
    route, _ = a._route("Was steht morgen an?", {})
    assert route["tool"] == "calendar_day" and calls == ["free"] and a.route_free_rejected == 0


def test_a_free_line_outside_the_language_is_rejected_and_the_constrained_call_decides():
    a, calls = assistant("Ich würde sagen: Termine morgen.", constrained_text="tasks_overdue")
    route, _ = a._route("Was steht morgen an?", {})
    assert route["tool"] == "tasks_overdue" and calls == ["free", "constrained"] and a.route_free_rejected == 1  # the fallback is the old path, unchanged


def test_without_the_switch_nothing_changes():
    a, calls = assistant("calendar_day|morgen")
    a.route_free = False
    route, _ = a._route("Was steht morgen an?", {})
    assert calls == ["constrained"] and route["tool"] == "tasks_overdue"
