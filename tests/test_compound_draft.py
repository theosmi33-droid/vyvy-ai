"""A mixed request (read parts plus ONE part that only proposes a task draft) keeps its read parts: they are answered, the draft is shown for confirmation, nothing is executed. Before, the whole sentence became the
draft and the readable parts were lost (accept4, 4 of 12 mixed requests). Two proposals, or a refused part, still take the single way; the confirmation is untouched."""

import json

from vyvy_core import acceptance as acc
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant


def make():
    d = acc.fixture()

    def chat(messages, schema):
        t = messages[-1]["content"].lower()
        if "überfällig" in t:
            return json.dumps({"tool": "tasks_overdue"})
        if "stunden" in t:
            return json.dumps({"tool": "time_sum", "period": "woche"})
        return json.dumps({"tool": "task_from_note", "text": messages[-1]["content"]})

    return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)


def test_the_read_part_is_answered_and_the_draft_is_only_proposed():
    for goal in ("Erinner mich an etwas; außerdem sag mir welche Aufgaben überfällig sind.", "Leg eine Aufgabe Rückruf Weber an und sag mir welche Aufgaben überfällig sind."):
        ans = make().ask(acc.ANNA, goal, acc.CATALOG)
        assert ans.status == "needs_confirmation" and ans.proposal and ans.proposal["action"] == "task.create"
        assert "überfällige Aufgaben" in ans.text and "noch nicht angelegt" in ans.text  # both parts are in the answer, the task is not created
        assert len(ans.trace["compound"]) == 2


def test_two_reads_and_one_draft_keep_all_three():
    ans = make().ask(acc.ANNA, "Erinner mich an das Angebot; außerdem sag mir welche Aufgaben überfällig sind und meine Stunden diese Woche.", acc.CATALOG)
    assert ans.status == "needs_confirmation" and "überfällige Aufgaben" in ans.text and "Gearbeitet" in ans.text


def test_a_single_draft_request_is_unchanged():
    ans = make().ask(acc.ANNA, "Erinner mich an das Angebot Weber bis Freitag.", acc.CATALOG)
    assert ans.status == "needs_confirmation" and "compound" not in ans.trace
