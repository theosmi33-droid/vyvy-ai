"""S10-005 (holdout): the model chose `calendar_find` and left the search word out although a name stands in the sentence; the engine then asked back. The argument is now taken from the text (a name that is no
noun, no day, no own name), never invented. General cause: a missing argument that the sentence contains."""

import json

from vyvy_core import acceptance as acc
from vyvy_core import tools as T
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant


def make(route):
    d = acc.fixture()
    d.events.append({"id": "e7", "tenant": "t1", "user": "anna", "date": "2026-12-10", "start": "11:15", "title": "Kontrolle Jens Wolf"})
    return Assistant(Scripted(lambda m, s: json.dumps(route)), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY)


def test_names_in_skips_misspelt_nouns_and_returns_the_names_in_order():
    assert T.names_in("Habe ich einen Terimn mit Jens Wolf?", {"anna"}) == ["Jens", "Wolf"]
    assert T.names_in("Wann ist der Termin mit Frau Jansen?", {"anna"}) == ["Frau", "Jansen"] or "Jansen" in T.names_in("Wann ist der Termin mit Frau Jansen?", {"anna"})
    assert T.names_in("Was steht morgen im Kalender?", {"anna"}) == []


def test_a_search_word_that_the_model_left_out_is_taken_from_the_sentence():
    ans = make({"tool": "calendar_find"}).ask(acc.ANNA, "Habe ich einen Terimn mit Jens Wolf?", acc.CATALOG)
    assert ans.status == "answered" and "11:15" in ans.text and ans.trace["calendar_query_completed_by_name"] == "Jens Wolf"


def test_a_query_of_the_model_is_not_replaced_and_a_sentence_without_a_name_still_asks_back():
    ans = make({"tool": "calendar_find", "query": "Kontrolle"}).ask(acc.ANNA, "Habe ich einen Termin mit Jens Wolf?", acc.CATALOG)
    assert "calendar_query_completed_by_name" not in ans.trace
    ans = make({"tool": "calendar_find"}).ask(acc.ANNA, "Habe ich dazu einen Termin?", acc.CATALOG)
    assert ans.status == "abstained" and "calendar_query_completed_by_name" not in ans.trace


def test_a_misspelt_month_name_is_read_as_that_month():
    import datetime as dt

    t = dt.date(2027, 1, 19)
    for text in ("Meine Arbeitszeit im Otkober 2026?", "Meine Arbeitszeit im Oktber 2026?", "Wie viele Stunden im Dezmber?"):
        found = T.periods_in(text, t)
        assert len(found) == 1 and found[0][0].day == 1, text
    assert T.periods_in("Was ist in Mai los?", t)[0][0].month == 5
