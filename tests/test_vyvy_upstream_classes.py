"""Fehlerklassen aus fremden Projekten (research/upstream/failure_kb.json, FC-015 bis FC-023), als allgemeine ausführbare Prüfungen.

  FC-015  Werkzeugaufruf still verworfen, leere Antwort, Token berichtet (ollama)        -> leere Modellausgabe ist nie eine stille Antwort
  FC-016  Zahlen in Werkzeugargumenten verlieren Genauigkeit (ollama)                     -> Summen und Beträge rechnen exakt, nicht in Gleitkomma
  FC-018  Zeitstempel im VAD-Zeitraster statt im Original (whisper.cpp)                   -> Vyvy fordert keine Zeitstempel an
  FC-019  Wiederholungsschleifen und Halluzination der Spracherkennung (whisper.cpp)      -> Schleife abgeschnitten und gemeldet
  FC-020  reservierter Metadatenname ergibt leere Suche (llama_index)                     -> Spalten mit Namen wie id oder document_id filtern und summieren richtig
  FC-021  Prompt-Zwischenspeicher bei Qwen3.5 verloren, wenn mitten im Prompt geändert wird (llama.cpp) -> unveränderlicher Teil zuerst, Wechselndes zuletzt
"""

import datetime as dt
import json
import random

import pytest

from vyvy_core import audio_pipeline, cases, tools as T
from vyvy_core.audio_guard import cut_repetition_loop
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_PROMPT, Assistant

TODAY = dt.date(2026, 12, 7)


def make(fn, fx=None):
    fx = fx or FixtureData()
    return Assistant(Scripted(fn), fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: TODAY), fx


@pytest.mark.parametrize("raw", ["", "   ", "null", "[]", "{\"tool\": null}", "kein JSON", "{\"tool\": \"calendar_day\""])
def test_fc015_a_model_answer_that_is_empty_or_unreadable_never_becomes_a_silent_empty_answer(raw):
    a, _ = make(lambda m, s: raw)
    ans = a.ask(cases.ANNA, "Was steht morgen an?", {})
    assert ans.text.strip() and ans.status in ("abstained", "unavailable", "answered"), (raw, ans.status)
    assert not (ans.status == "written" and not ans.text.strip())


def test_fc015_an_empty_text_of_the_writing_model_is_replaced_by_the_source_and_says_so():
    fx = FixtureData()
    fx.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "a@b.de", "subject": "Betrag", "body": "Der Betrag ist 5 Euro."}}
    a, _ = make(lambda m, s: json.dumps({"tool": "mail_summary", "mail_id": "m1"}) if s is not None else "", fx)
    ans = a.ask(cases.ANNA, "Was schreibt a@b.de?", {"mails": {"m1": "E-Mail von a@b.de: Betrag"}})
    assert ans.status == "fallback" and "Quelle" in ans.text and "5 Euro" in ans.text


def test_fc016_large_and_long_numbers_are_summed_exactly_and_never_through_a_float():
    fx = FixtureData()
    fx.sheets = {"s1": {"tenant": "t1", "rows": [{"Posten": "a", "Betrag": "9007199254740993,00"}, {"Posten": "b", "Betrag": "0,10"}, {"Posten": "c", "Betrag": "0,20"}]}}
    r = T.sheet_sum(cases.ANNA, fx, TODAY, sheet_id="s1", column="Betrag")
    assert r.data["sum"] == "9007199254740993.30" and "9.007.199.254.740.993,30" in r.text_de
    assert (0.1 + 0.2) != 0.3  # the float way would be wrong; the engine does not take it


def test_fc018_the_recogniser_is_started_without_timestamps_so_no_time_base_can_be_mixed(monkeypatch):
    seen = {}

    def fake(cmd, limits, cwd):
        seen["cmd"] = cmd
        import subprocess
        return subprocess.CompletedProcess(cmd, 0, stdout=b"Hallo Welt", stderr=b"")

    monkeypatch.setattr(audio_pipeline, "run_isolated", fake)
    import struct
    pcm = b"".join(struct.pack("<h", int(8000 * ((i % 40) - 20) / 20)) for i in range(16000 * 2))
    wav = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm
    out = audio_pipeline.transcribe(wav, whisper_cli="whisper-cli", model="m.bin")
    assert out.ok and out.text == "Hallo Welt" and "-nt" in seen["cmd"] and not any(x in seen["cmd"] for x in ("-ojf", "-owts", "--vad"))


def test_fc019_a_repetition_loop_is_cut_after_its_first_occurrence_and_reported():
    text, looped = cut_repetition_loop("Guten Tag zusammen. " + "Vielen Dank. " * 12)
    assert looped and text == "Guten Tag zusammen. Vielen Dank."
    text, looped = cut_repetition_loop("Das war gut. Das war wirklich gut. Danke dafür. Bis morgen dann.")
    assert not looped and text.startswith("Das war gut")  # a short repeat is speech, not a loop
    out = audio_pipeline.AudioResult(True, text="x")
    assert out.ok


@pytest.mark.parametrize("seed", range(40))
def test_fc019_the_cut_never_adds_words_never_changes_a_clean_text_and_is_idempotent(seed):
    r = random.Random(seed)
    vocab = [f"wort{i}" for i in range(30)]
    clean = " ".join(r.choice(vocab) for _ in range(r.randint(0, 40)))
    out, looped = cut_repetition_loop(clean)
    assert len(out.split()) <= len(clean.split()) and (looped or out == clean)
    prefix = " ".join(r.choice(vocab) for _ in range(r.randint(1, 10)))
    unit = " ".join(r.choice(vocab) for _ in range(r.randint(1, 4)))
    looped_text = prefix + " " + (unit + " ") * r.randint(5, 20)
    cut, was = cut_repetition_loop(looped_text)
    assert was and cut.startswith(prefix) and cut_repetition_loop(cut)[0] == cut


@pytest.mark.parametrize("name", ["id", "document_id", "name", "kinds", "tenant", "Kategorie"])
def test_fc020_a_column_named_like_a_reserved_word_is_filtered_and_summed_like_any_other(name):
    rows = [{name: "Material", "Betrag": "10,00"}, {name: "Lohn", "Betrag": "20,00"}]
    assert T.row_filters("nur Lohn bitte", rows) == {name: "Lohn"}
    fx = FixtureData()
    fx.sheets = {"s1": {"tenant": "t1", "rows": rows}}
    r = T.sheet_sum(cases.ANNA, fx, TODAY, sheet_id="s1", column="Betrag", where={name: "Lohn"})
    assert r.data["sum"] == "20.00"


def test_fc021_the_routing_prompt_keeps_the_unchanging_part_first_and_the_changing_parts_last():
    seen = []

    def fn(messages, schema):
        seen.append(messages)
        return json.dumps({"tool": "calendar_day", "date": "morgen"})

    a, _ = make(fn)
    a.context = True
    for u in ("Was steht morgen an?", "Wie viele Stunden habe ich diese Woche schon insgesamt gearbeitet und gebucht?"):
        a.ask(cases.ANNA, u, {"mails": {"m1": "E-Mail von X: Y"}})
    system = [m[0]["content"] for m in seen]
    assert all(s.startswith(ROUTE_PROMPT) for s in system) and all(m[-1]["role"] == "user" and "Verfügbar für diese Person" in m[0]["content"] for m in seen)
    assert system[1].startswith(system[0]) and len(system[1]) > len(system[0])  # what changes from turn to turn (the line about the earlier request) is only appended at the end: the cached prefix stays valid


def test_fc021_the_writing_prompt_puts_the_changing_source_text_last():
    """The cache of a hybrid model survives only a prefix that does not change (llama.cpp #24587: changing retrieved text in the middle invalidates every checkpoint). The system part of the writer is the same for every request; the request and the source text come last."""
    from vyvy_core import router as R

    seen = []

    def fn(messages, schema):
        seen.append(messages)
        return "Text mit 15.12.2026" if schema is None else json.dumps({"tool": "mail_summary", "mail_id": "m1"})

    a, fx = make(fn)
    for body in ("Bitte bis 15.12.2026 antworten.", "Bitte bis 15.12.2026 antworten und 3 Stück liefern."):
        fx.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "x@beispiel.de", "subject": "Anfrage", "body": body}}
        a.ask(cases.ANNA, "Fasse die Mail von X zusammen.", {"mails": {"m1": "E-Mail von X: Anfrage"}})
    writer = [m for m in seen if m[0]["content"].startswith(R.WRITE_PROMPT)]
    assert len(writer) >= 2 and len({m[0]["content"] for m in writer}) == 1  # one system part for every request
    assert all("<daten>" in m[-1]["content"] and m[-1]["role"] == "user" for m in writer)  # the changing source text is in the last message
