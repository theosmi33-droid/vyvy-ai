"""Mehrere Anliegen in einer Anfrage (RC2-Befund, Familie unvollständige Teilaufgaben): das Modell nennt die weiteren Anliegen, der Code beantwortet jedes einzeln.

Heute ist Montag, der 07.12.2026. Das Modell ist durch Skripte ersetzt; gemessen wird der Weg, nicht das Modell.
"""

import datetime as dt
import json

from vyvy_core import cases
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import PARTS_LINE, ROUTE_SCHEMA, ROUTE_SCHEMA_PARTS, Assistant

TODAY = dt.date(2026, 12, 7)
UTTERANCE = "Was steht morgen an, und welche Aufgaben sind überfällig?"


def _assistant(script, parts):
    fx = FixtureData()
    chat = Scripted(lambda messages, schema: json.dumps(script(messages[-1]["content"])))
    return Assistant(chat, fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY, parts=parts)


def _script(text):
    if "überfällig" in text and "morgen" in text:
        return {"tool": "calendar_day", "date": "morgen", "rest": "welche Aufgaben sind überfällig?"}
    return {"tool": "tasks_overdue"} if "überfällig" in text else {"tool": "calendar_day", "date": "morgen"}


def test_the_schema_offers_rest_only_when_the_switch_is_on():
    assert all("rest" not in b["properties"] for b in ROUTE_SCHEMA["anyOf"])
    assert all("rest" in b["properties"] for b in ROUTE_SCHEMA_PARTS["anyOf"]) and "rest" in PARTS_LINE


def test_every_concern_the_model_names_is_answered_and_none_is_dropped():
    ans = _assistant(_script, True).ask(cases.ANNA, UTTERANCE, {})
    assert [p["tool"] for p in ans.trace["parts"]] == ["calendar_day", "tasks_overdue"]
    assert ans.status in ("answered", "partial")


def test_a_rest_that_is_not_in_the_words_of_the_request_is_not_followed():
    def script(text):
        return {"tool": "calendar_day", "date": "morgen", "rest": "Kontostand der Firma prüfen"}

    ans = _assistant(script, True).ask(cases.ANNA, "Was steht morgen an?", {})
    assert "parts" not in ans.trace


def test_without_the_switch_rest_changes_nothing():
    ans = _assistant(_script, False).ask(cases.ANNA, "Was steht morgen an?", {})
    assert "parts" not in ans.trace


def test_the_concerns_of_a_request_are_split_at_the_markers_and_nothing_is_lost():
    parts = Assistant._parts
    assert parts("also sag mir was morgen ansteht dann die überfälligen Aufgaben und was die Frau Kolb schreibt") == ["also sag mir was morgen ansteht", "die überfälligen Aufgaben", "was die Frau Kolb schreibt"]
    assert parts("Drei Sachen: erstens was liegt Mittwoch an, zweitens wie viele Stunden im November und drittens trag mir den Zahnarzt ein") == ["was liegt Mittwoch an", "wie viele Stunden im November", "trag mir den Zahnarzt ein"]
    assert parts("Hm, welche Termine stehen morgen an und welche Aufgaben sind überfällig?") == ["Hm, welche Termine stehen morgen an", "welche Aufgaben sind überfällig?"]
    assert parts("Stunden im November und Dezember") == ["Stunden im November und Dezember"]
    assert parts("Wie wird das Wetter? Und was hab ich terminlich?") == ["Wie wird das Wetter", "was hab ich terminlich?"]
    assert len(parts("Guten Morgen! Was will Fischer von mir? Das brauche ich gleich für ein Gespräch.")) == 1  # a remark after the question is no second request


def _by_words(messages, schema):
    text = messages[-1]["content"].lower()
    if "überfällig" in text:
        return json.dumps({"tool": "tasks_overdue"})
    if "wetter" in text or "regen" in text:
        return json.dumps({"tool": "none"})
    if "mittwoch" in text:
        return json.dumps({"tool": "calendar_day", "date": "Mittwoch"})
    return json.dumps({"tool": "calendar_day", "date": "morgen"})


def _assistant_by_words():
    fx = FixtureData()
    return Assistant(Scripted(_by_words), fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY)


def test_two_days_in_one_request_are_two_answers_not_one():
    ans = _assistant_by_words().ask(cases.ANNA, "Welche Termine hab ich morgen und dann auch am Mittwoch?", {})
    assert [p["tool"] for p in ans.trace["parts"]] == ["calendar_day", "calendar_day"]
    assert "08.12.2026" in ans.text and "09.12.2026" in ans.text


def test_a_part_without_a_tool_is_named_while_the_others_are_answered():
    ans = _assistant_by_words().ask(cases.ANNA, "Wie wird das Wetter morgen? Und welche Aufgaben sind überfällig?", {})
    assert ans.status == "partial" and "Wetter" in ans.text and "überfällig" in ans.text.lower()


def test_after_a_compound_request_a_follow_up_refers_to_the_last_part():
    a = _assistant_by_words()
    a.ask(cases.ANNA, "Was steht morgen an und welche Aufgaben sind überfällig?", {})
    assert a.history[-1]["tool"] == "tasks_overdue"


def test_the_router_is_told_what_was_asked_before_only_with_the_switch():
    seen = []

    def script(messages, schema):
        seen.append(messages[0]["content"])
        return json.dumps({"tool": "calendar_day", "date": "morgen"})

    def make(ctx):
        fx = FixtureData()
        return Assistant(Scripted(script), fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY, context=ctx)

    for ctx in (False, True):
        seen.clear()
        a = make(ctx)
        a.ask(cases.ANNA, "Was steht morgen an?", {})
        a.ask(cases.ANNA, "Und wie sieht es mit dem Rest der Woche für Kundentermine aus?", {})
        assert (any("Vorher fragte die Person: „Was steht morgen an?“" in s for s in seen)) is ctx


def test_one_calculation_over_several_sentences_is_never_split_into_parts():
    """Lab suite (Edge 49974727630) d08 and s06: "Ich muss um 9:00 Uhr da sein, die Anreise dauert 3 Stunden 20 Minuten, dazu 30 Minuten Puffer. Wann …?" was split and one part
    went to the calendar ("Einen Termin … finde ich nicht"). A calculation is one concern; an enumeration of different requests is still split."""
    def script(text):
        return {"tool": "calendar_find", "query": "Termin um 9:00 Uhr"} if "9:00" in text else {"tool": "none"}

    a = _assistant(script, False)
    for frage in ("Ich muss um 9:00 Uhr da sein, die Anreise dauert 3 Stunden 20 Minuten, dazu 30 Minuten Puffer. Wann muss ich spätestens losfahren?",
                  "Ein Projekt hat ein Budget von 20.000 Euro netto. Bereits ausgegeben sind 7.450 Euro netto und eine Rechnung über 4.760 Euro brutto bei 19 Prozent liegt vor. Wie viel Budget bleibt netto?"):
        assert a._compound(cases.ANNA, frage, {}) is None, frage
    assert _assistant(_script, False)._compound(cases.ANNA, UTTERANCE, {}) is not None  # two different requests stay two parts
