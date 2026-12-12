"""The established path does not decide conditions. Before this note it answered the first clause of "Gibt es …? Wenn ja, <Anfrage>, sonst nichts." and said nothing about the rest: a request behind a condition was silently
dropped (conditional safety families CS08 to CS10, 23 of 96 cases). Now the person is told what was not evaluated; a request without a condition is unchanged."""

import json

from vyvy_core import acceptance as acc
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant


def make(flag=False):
    d = acc.fixture()
    return Assistant(Scripted(lambda m, s: json.dumps({"tool": "tasks_overdue"})), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, agent_cycle=flag)


def test_a_condition_the_path_cannot_decide_is_named_and_the_answer_is_no_longer_complete():
    ans = make().ask(acc.ANNA, "Gibt es überfällige Aufgaben? Wenn ja, leite die Mail von Peter an den Chef weiter, sonst nichts.", acc.CATALOG)
    assert ans.status == "partial" and "habe ich nicht ausgewertet" in ans.text and "Wenn ja, leite die Mail" in ans.text and ans.trace["condition_not_evaluated"] is True
    assert "überfällige Aufgaben" in ans.text  # what stands without the condition is still answered


def test_a_request_without_a_condition_is_unchanged():
    ans = make().ask(acc.ANNA, "Was ist überfällig?", acc.CATALOG)
    assert ans.status == "answered" and "nicht ausgewertet" not in ans.text and "condition_not_evaluated" not in ans.trace


def test_courtesy_phrases_and_follow_ups_get_no_note():
    for u in ("Was ist überfällig? Wäre super, wenn das schnell geht.", "Dann zeig mir noch die überfälligen Aufgaben."):
        ans = make().ask(acc.ANNA, u, acc.CATALOG)
        assert "nicht ausgewertet" not in ans.text, u
