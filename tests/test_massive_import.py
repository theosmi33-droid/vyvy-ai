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
    assert table["calendar_set"][0] == "weak" and table["calendar_remove"][0] == "unsupported_action" and table["email_sendemail"][0] == "unsupported_action"  # calendar_set mischt Erinnerungen (Aufgabe) und Termine: keine Wahrheit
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


def test_the_balanced_mix_is_capped_even_across_intents_reproducible_and_never_draws_weak():
    table = M.intent_table(SPEC)
    rows = [{"id": str(i), "partition": "train", "intent": it, "utt": f"{it} {i}"} for it in ("weather_query", "calendar_remove", "email_sendemail") for i in range(40)]
    rows += [{"id": f"w{i}", "partition": "train", "intent": "lists_createoradd", "utt": "liste"} for i in range(20)]
    rows += [{"id": f"t{i}", "partition": "test", "intent": "weather_query", "utt": "test"} for i in range(5)]
    mapped, _, _ = M.classify_rows(rows, table)
    mix = M.balanced_mix(mapped, {"unsupported_action": 30, "weak": 99}, seed=3)
    assert len(mix) == 30 and {m["partition"] for m in mix} == {"train"} and all(m["class"] != "weak" for m in mix)
    per = {i: sum(1 for m in mix if m["intent"] == i) for i in ("weather_query", "calendar_remove", "email_sendemail")}
    assert max(per.values()) - min(per.values()) <= 1, per  # no intent fills the class alone
    assert [m["id"] for m in mix] == [m["id"] for m in M.balanced_mix(mapped, {"unsupported_action": 30}, seed=3)]


def test_the_training_mix_has_only_certain_targets_and_a_small_capped_share(tmp_path):
    rows = [{"id": str(i), "locale": "de-DE", "partition": "train", "intent": it, "utt": f"{it} {i}"} for it in ("weather_query", "calendar_remove", "play_music", "calendar_query", "lists_query") for i in range(900)]
    src = tmp_path / "de-DE.jsonl"
    src.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    mix = tmp_path / "mix.jsonl"
    assert M.main(["--jsonl", str(src), "--out-dir", str(tmp_path / "o"), "--mix-out", str(mix)]) in (0, 2)
    got = [json.loads(line) for line in mix.read_text(encoding="utf-8").splitlines()]
    assert {g["target"] for g in got} == {"decline|nicht_unterstuetzt", "none"}
    assert sum(g["target"] == "decline|nicht_unterstuetzt" for g in got) == 500 and sum(g["target"] == "none" for g in got) == 400
    assert all(g["license"] == "CC-BY-4.0" and g["source"] == "massive-de-DE" for g in got)
