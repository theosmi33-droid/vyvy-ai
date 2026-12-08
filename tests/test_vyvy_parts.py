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
