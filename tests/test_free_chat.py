"""Free chat (experimental, off): a general question the tools cannot answer is answered from the model's knowledge, labelled, with no tool, no data and no right; anything about own data stays declined."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core import tools as T  # noqa: E402
from vyvy_core.auth import Ledger, Policy  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA, Assistant  # noqa: E402


def assistant(replies, free):
    it = iter(replies)
    seen = []

    def chat(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "none"})
        seen.append(messages)
        return next(it)

    d = acc.fixture()
    a = Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, fast=False)
    a.free_chat = free
    return a, seen


def test_the_switch_is_off_by_default_and_the_honest_decline_stays():
    a, seen = assistant(["Warschau"], free=False)
    r = a.ask(acc.ANNA, "Wie heißt die Hauptstadt von Polen?", acc.CATALOG)
    assert r.status == "abstained" and "Datengrundlage" in r.text and seen == []


def test_a_general_question_is_answered_labelled_and_without_sources_or_tools():
    a, seen = assistant(["Die Hauptstadt von Polen ist Warschau."], free=True)
    r = a.ask(acc.ANNA, "Wie heißt die Hauptstadt von Polen?", acc.CATALOG)
    assert r.status == "written" and "Warschau" in r.text and "ohne Quelle" in r.text
    assert r.sources == [] and r.trace["tool"] == "free_chat" and r.provenance["origin"] == "ai_generated"
    assert "Daten" in seen[0][0]["content"]  # the writer is told that it has no access to data
    r2 = a.ask(acc.ANNA, "Und die von Österreich?", acc.CATALOG)  # the conversation is carried as plain text
    assert a.state.chat_log[0][0].startswith("Wie heißt") and len(a.state.chat_log) in (1, 2)


def test_questions_about_own_data_are_never_answered_from_general_knowledge():
    for q in ("Welche Termine habe ich morgen?", "Wie hoch ist meine letzte Rechnung?", "Was steht im Vertrag mit Weber?", "Wie viele Stunden haben wir bei uns gebucht?", "umsatz brandt 2017", "Wie hoch war der Umsatz mit Hartmann & Söhne im Jahr 2015?", "Welche Rendite hatte Eichholz GmbH im Jahr 2020?"):
        assert T.free_chat_ok(q, acc.CATALOG) is False, q
    for q in ("Wie heißt die Hauptstadt von Polen?", "Erkläre mir den Unterschied zwischen Netto und Brutto.", "Schreibe ein kurzes Gedicht über den Herbst."):
        assert T.free_chat_ok(q, acc.CATALOG) is True, q


def test_fragments_of_a_few_words_are_never_free_chat():
    assert T.free_chat_ok("was will vogel", acc.CATALOG) is False and T.free_chat_ok("Hallo", acc.CATALOG) is False


def test_no_answer_is_given_when_the_model_returns_nothing():
    a, _ = assistant([""], free=True)
    r = a.ask(acc.ANNA, "Wie heißt die Hauptstadt von Polen?", acc.CATALOG)
    assert r.status == "abstained"
