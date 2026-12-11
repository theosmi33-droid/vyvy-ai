"""Externe Daten (MASSIVE, CC-BY-4.0): die Zuordnungstabelle ist eindeutig, die Einlesefunktion zählt je Klasse und Partition, unbekannte Absichten werden gemeldet statt still zugeordnet."""

from __future__ import annotations

import json

from tools.router_train import massive_import as M

SPEC = json.loads(M.MAP.read_text(encoding="utf-8"))
ALL_MASSIVE_INTENTS = 60  # MASSIVE 1.1 hat 60 Absichten


def test_every_intent_is_in_exactly_one_class_and_the_table_names_the_license():
    table = M.intent_table(SPEC)  # wirft bei einer Absicht in zwei Klassen
    assert len(table) == ALL_MASSIVE_INTENTS, len(table)
    assert SPEC["source"]["license"] == "CC-BY-4.0" and SPEC["source"]["attribution"]
    assert table["calendar_set"][0] == "unsupported_action" and table["email_sendemail"][0] == "unsupported_action"
    assert table["calendar_query"][1] == ["calendar_day", "calendar_find"]


def test_a_duplicate_intent_in_the_table_is_refused():
    bad = {"classes": {"a": {"expect": [], "intents": ["x"]}, "b": {"expect": [], "intents": ["x"]}}}
    try:
        M.intent_table(bad)
    except ValueError:
        return
    raise AssertionError("doppelte Absicht wurde angenommen")


def test_rows_are_counted_per_class_and_partition_and_unknown_intents_are_reported():
    table = M.intent_table(SPEC)
    rows = [{"id": "1", "partition": "train", "intent": "calendar_query", "utt": "was steht morgen an"},
            {"id": "2", "partition": "test", "intent": "email_sendemail", "utt": "schick eine mail an anna"},
            {"id": "3", "partition": "test", "intent": "play_music", "utt": "spiel etwas"},
            {"id": "4", "partition": "dev", "intent": "neue_absicht", "utt": "?"}]
    mapped, counts, unknown = M.classify_rows(rows, table)
    assert [m["class"] for m in mapped] == ["calendar_read", "unsupported_action", "out_of_domain"]
    assert counts[("unsupported_action", "test")] == 1 and unknown == {"neue_absicht"}
