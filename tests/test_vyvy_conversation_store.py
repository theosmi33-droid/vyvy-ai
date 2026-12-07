import datetime as dt
import json
import sqlite3

import pytest

from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.auth import Identity, Ledger, Policy
from vyvy_core.conversation_store import ConversationStore
from vyvy_core.data import FixtureData
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant

T0 = dt.datetime(2026, 12, 8, 9, 0, tzinfo=dt.timezone.utc)
SESSION = "sess-0001-abcd"
PETER = Identity("peter", "t1", frozenset({"buero"}))
BORIS = Identity("boris", "t2", frozenset({"buero"}))


def test_only_references_are_kept_never_words_and_only_for_the_same_person_and_session(tmp_path):
    s = ConversationStore(tmp_path / "c.db")
    hist = [{"tool": "mail_summary", "route": {"tool": "mail_summary", "mail_id": "m1", "text": "Vertraulicher Notiztext", "query": "Gehalt", "date": None}}]
    s.save(ANNA, SESSION, hist, T0)
    assert s.load(ANNA, SESSION, T0) == [{"tool": "mail_summary", "route": {"tool": "mail_summary", "mail_id": "m1"}}]
    raw = json.dumps(sqlite3.connect(tmp_path / "c.db").execute("select * from conversation").fetchall())
    assert "Vertraulicher" not in raw and "Gehalt" not in raw
    assert s.load(PETER, SESSION, T0) == [] and s.load(BORIS, SESSION, T0) == [] and s.load(ANNA, "andere-sitzung-1", T0) == [] and s.load(ANNA, "../etc", T0) == []


def test_a_conversation_expires_and_can_be_forgotten_at_once(tmp_path):
    s = ConversationStore(tmp_path / "c.db", ttl_hours=24)
    s.save(ANNA, SESSION, [{"tool": "calendar_day", "route": {"tool": "calendar_day", "date": "morgen"}}], T0)
    assert s.load(ANNA, SESSION, T0 + dt.timedelta(hours=23))
    assert s.load(ANNA, SESSION, T0 + dt.timedelta(hours=25)) == []
    s.save(ANNA, SESSION, [{"tool": "calendar_day", "route": {"tool": "calendar_day", "date": "morgen"}}], T0)
    s.forget(ANNA, SESSION)
    assert s.load(ANNA, SESSION, T0) == []
    s.save(ANNA, SESSION, [{"tool": "x", "route": {}}], T0)
    assert s.forget_user(ANNA) == 1 and s.load(ANNA, SESSION, T0) == []
    for bad in (0, 721):
        with pytest.raises(ValueError):
            ConversationStore(tmp_path / "d.db", ttl_hours=bad)
    with pytest.raises(ValueError):
        s.save(ANNA, "kurz", [], T0)


def test_a_follow_up_works_after_a_restart_and_is_authorised_again(tmp_path):
    fx = FixtureData()
    fx.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": "2026-12-09", "start": "10:30", "title": "Workshop"}]
    grants = {k: set(v) for k, v in GRANTS.items()}

    def make():
        return Assistant(Scripted(lambda m, s: json.dumps({"tool": "none"})), fx, Policy(grants, fx.owner_of), Ledger(), today=lambda: TODAY)

    store = ConversationStore(tmp_path / "c.db")
    first = make()
    first.history = [{"tool": "calendar_day", "route": {"tool": "calendar_day", "date": "morgen"}}]
    store.save(ANNA, SESSION, first.history, T0)
    second = make()  # new process, new object, no memory of its own
    second.history = store.load(ANNA, SESSION, T0)
    ans = second.ask(ANNA, "und übermorgen?", {})
    assert ans.status == "answered" and "Workshop" in ans.text
    grants["buero"] = set()  # the right is withdrawn: the stored reference does not grant anything
    third = make()
    third.history = store.load(ANNA, SESSION, T0)
    assert third.ask(ANNA, "und übermorgen?", {}).status in ("refused", "abstained")
