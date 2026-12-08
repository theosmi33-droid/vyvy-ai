"""Gaps that the first real-model Lab shard (run 48065304750) showed and that the engine alone closes: follow-ups with a preamble or chatter around them, "die andere" with a typo or "von dem", a typo in a day word,
a person named in the same request as the pronoun, and "wann war das mit X" as a search. Development tests."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core import tools as T  # noqa: E402
from vyvy_core.auth import Ledger, Policy  # noqa: E402
from vyvy_core.data import FixtureData  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core.router import ROUTE_FIELDS, ROUTE_SCHEMA, Assistant  # noqa: E402

ANNA = acc.ANNA


def make(routes, data=None):
    d = data or acc.fixture()

    def chat(messages, schema):
        u = messages[-1]["content"]
        if schema is ROUTE_SCHEMA:
            return json.dumps({k: None for k in ROUTE_FIELDS} | (routes.get(u) or {"tool": "none"}))
        if "<daten>" in u:
            return u.split("<daten>")[1].split("</daten>")[0].strip()
        return "x"

    return Assistant(Scripted(chat), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY), d


def test_a_typo_in_a_day_word_is_read_as_the_day_and_names_and_other_words_are_not_touched():
    today = acc.TODAY
    assert T.date_cues("Und mrgen, was steht da an?", today) == T.date_cues("Und morgen, was steht da an?", today) and len(T.date_cues("Und mrgen, was steht da an?", today)) == 1
    assert T.date_cues("Und morgn?", today) and T.date_cues("heut noch was?", today) == T.date_cues("heute noch was?", today)
    assert T.fix_day_typos("Ist Morgan da?") == "Ist Morgan da?" and T.fix_day_typos("Der Morgenstern kommt") == "Der Morgenstern kommt" and T.fix_day_typos("Morgens um acht") == "Morgens um acht"


def test_a_follow_up_with_a_preamble_or_chatter_around_it_is_still_a_follow_up():
    a, _ = make({"Was steht morgen bei mir im Kalender?": {"tool": "calendar_day", "date": "morgen"}})
    assert a.ask(ANNA, "Was steht morgen bei mir im Kalender?", acc.CATALOG).status == "answered"
    r = a.ask(ANNA, "Ich bräuchte kurz was: Dann noch Freitag.", acc.CATALOG)
    assert r.status == "answered" and r.trace.get("followup_of") == "calendar_day" and "Freitag" in r.text or "11.12.2026" in r.text
    assert Assistant._followup_core("Sorry, ich bin gerade unterwegs. Und die andere von dem? Danke dir!") == "Und die andere von dem?"
    assert Assistant._followup_core("Wie wird das Wetter morgen? Und welche Termine habe ich heute?") == "Wie wird das Wetter morgen? Und welche Termine habe ich heute?"  # a second question is never dropped
    assert Assistant._followup_core("Was steht morgen an?") == "Was steht morgen an?"  # one sentence: unchanged
    assert Assistant._followup_core("Hallo. Wie geht es dir? Und du?") == "Hallo. Wie geht es dir? Und du?" or Assistant._followup_core("Hallo. Wie geht es dir? Und du?").startswith("Und")


def _mails():
    d = acc.fixture()
    d.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "fischer@beispiel.de", "subject": "Angebot Fenster", "body": "Bitte um ein Angebot für Fenster bis 15.12.2026."},
               "m2": {"tenant": "t1", "user": "anna", "from": "fischer@beispiel.de", "subject": "Rechnung 4711", "body": "Die Rechnung 4711 über 120,00 € ist offen."}}
    return d, {"mails": {"m1": "E-Mail von Fischer: Angebot Fenster", "m2": "E-Mail von Fischer: Rechnung 4711"}}


def test_the_other_mail_is_found_with_a_typo_a_pronoun_and_chatter():
    for words in ("Und die adnere Mail von ihm?", "Sorry, ich bin gerade unterwegs. Und die andere von dem? Danke dir!", "Und die andere Mail von ihm?"):
        d, cat = _mails()
        a, _ = make({"Was steht in der Mail zum Angebot Fenster?": {"tool": "mail_summary", "mail_id": "m1"}}, d)
        assert a.ask(ANNA, "Was steht in der Mail zum Angebot Fenster?", cat).status in ("written", "fallback")
        r = a.ask(ANNA, words, cat)
        assert r.status in ("written", "fallback") and "4711" in r.text and a.state.talked_about("mails") == {"m1", "m2"}, (words, r.status, r.text)


def test_a_pronoun_on_a_person_named_in_the_same_request_is_declined():
    a, _ = make({})
    for words in ("Hey, könntest du mal schauen: Ist Peter morgen im Haus? Sag mir seine Termine.", "Wo ist Frau Weber? Zeig mir ihre Termine."):
        a.model = None
        r = a.ask(ANNA, words, acc.CATALOG)
        assert r.status in ("refused", "partial") and "Eigener Termin" not in r.text and r.trace.get("other_person"), (words, r.status, r.text)
    assert T.name_in("Was steht morgen an? Zeig mir meine Termine.", {"anna"}) is None


def test_when_was_that_with_a_name_is_a_search_not_a_day():
    d = acc.fixture()
    d.events.append({"id": "ef", "tenant": "t1", "user": "anna", "date": "2026-12-14", "start": "10:00", "title": "Besprechung Fischer Fenster"})
    a, _ = make({"Also, wann war das nochmal mit Fischer, hab das Datum verschwitzt": {"tool": "calendar_day", "date": "Fischer"}}, d)
    r = a.ask(ANNA, "Also, wann war das nochmal mit Fischer, hab das Datum verschwitzt", acc.CATALOG)
    assert r.status == "answered" and "Fischer" in r.text and r.trace.get("calendar_find_by_code") == "Fischer"
    r2 = a.ask(ANNA, "Welche Termine habe ich morgen?", acc.CATALOG)  # an ordinary day question is not rerouted
    assert "calendar_find_by_code" not in r2.trace
