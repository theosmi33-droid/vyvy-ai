"""DS-05: Aufbewahrung begrenzt, Löschung möglich. Ledger der Idempotenz: abgeschlossene Ergebnisse verfallen nach einer Frist, unklare Aktionen nie; ein Bestand ohne Zeitspalte wird nicht überraschend geleert."""

import datetime as dt
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core.auth import ConfirmationSeal, Identity, Ledger, ReplayRisk, SqliteLedgerStore  # noqa: E402

KEY = b"k" * 32
ANNA = Identity("anna", "t1", frozenset({"clerk"}))

NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)


def _run():
    return {"status": "done", "id": 1}


def test_finished_outcomes_expire_after_the_window_and_unclear_ones_never(tmp_path):
    db = tmp_path / "ledger.db"
    led = Ledger(store=SqliteLedgerStore(db))
    led.register_confirmer(ConfirmationSeal(KEY, 30))
    led.execute_once("alt", _run, lambda: None)
    led.execute_once("neu", _run, lambda: None)
    led.store._con.execute("UPDATE ledger SET updated=? WHERE key='alt'", ((NOW - dt.timedelta(days=40)).isoformat(),))
    led.store.put("unklar", "in_flight")
    led.store._con.execute("UPDATE ledger SET updated=? WHERE key='unklar'", ((NOW - dt.timedelta(days=400)).isoformat(),))
    assert led.purge(30, NOW) == 1
    assert "alt" not in led.done and "neu" in led.done
    assert {k for k, *_ in led.store.load()} == {"neu", "unklar"}
    again = Ledger(store=SqliteLedgerStore(db))
    assert "unklar" in again.unknown and "alt" not in again.done  # after a restart: the unclear action is still unclear, the expired one is gone


def test_a_window_below_one_day_is_refused_and_a_ledger_without_a_store_has_nothing_to_purge():
    with pytest.raises(ValueError):
        SqliteLedgerStore(":memory:").purge_done(0)
    led = Ledger()
    led.register_confirmer(ConfirmationSeal(KEY, 30))
    assert led.purge(30) == 0


def test_a_store_from_before_the_retention_rule_is_not_emptied_by_surprise(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE ledger (key TEXT PRIMARY KEY, state TEXT NOT NULL, outcome TEXT)")
    con.execute("INSERT INTO ledger VALUES ('k', 'done', '{\"status\": \"done\"}')")
    con.commit()
    con.close()
    store = SqliteLedgerStore(db)
    assert store.purge_done(1, NOW) == []  # its rows count as written when it was upgraded, which is now, not as old
    assert [k for k, *_ in store.load()] == ["k"]


def _clock(start):
    box = {"t": start}
    return (lambda: box["t"]), box


def test_an_old_confirmation_is_refused_before_the_ledger_and_cannot_run_again_after_a_purge(tmp_path, monkeypatch):
    now, box = _clock(NOW)
    monkeypatch.setattr("vyvy_core.auth._now", now)  # the ledger writes with the same clock: with the real one this test failed from 24.12.2026, 12:00 UTC
    seal = ConfirmationSeal(KEY, 30, now)
    led = Ledger(store=SqliteLedgerStore(tmp_path / "l.db"))
    led.register_confirmer(seal)
    sent = {"n": 0}

    def run():
        sent["n"] += 1
        return {"status": "done"}

    args = {"title": "Angebot", "due": "2026-12-10"}
    token = seal.issue(ANNA, "task.create", args)
    assert seal.check(ANNA, "task.create", args, token["issued"], token["mac"]) is None
    led.execute_once("k", run, lambda: None)
    assert sent["n"] == 1
    box["t"] = NOW + dt.timedelta(days=45)  # the outcome is old enough to be forgotten, the confirmation is far past its validity
    assert led.purge(30, box["t"]) == 1
    assert "abgelaufen" in seal.check(ANNA, "task.create", args, token["issued"], token["mac"])  # the old confirmation is refused by the seal, the ledger is never asked again
    assert sent["n"] == 1


def test_a_changed_or_foreign_or_future_confirmation_is_refused():
    now, box = _clock(NOW)
    seal = ConfirmationSeal(KEY, 30, now)
    args = {"title": "Angebot"}
    t = seal.issue(ANNA, "task.create", args)
    assert seal.check(ANNA, "task.create", {"title": "Anderes"}, t["issued"], t["mac"])
    assert seal.check(Identity("boris", "t1", frozenset({"clerk"})), "task.create", args, t["issued"], t["mac"])
    assert seal.check(ANNA, "task.create", args, t["issued"], "0" * 64) and seal.check(ANNA, "task.create", args, None, None)
    assert seal.check(ANNA, "task.create", args, "kein Datum", t["mac"])
    box["t"] = NOW - dt.timedelta(hours=1)  # a time of issue in the future
    assert seal.check(ANNA, "task.create", args, t["issued"], t["mac"])
    with pytest.raises(ValueError):
        ConfirmationSeal(b"kurz")


def test_the_ledger_refuses_to_forget_while_any_confirmer_has_no_expiry_or_the_window_is_too_short(tmp_path):
    led = Ledger(store=SqliteLedgerStore(tmp_path / "l.db"))
    with pytest.raises(ReplayRisk):
        led.purge(30)  # nobody registered
    led.register_confirmer(None)  # a confirmer whose confirmations never expire
    with pytest.raises(ReplayRisk):
        led.purge(30)
    led2 = Ledger(store=SqliteLedgerStore(tmp_path / "l2.db"))
    led2.register_confirmer(ConfirmationSeal(KEY, 60 * 24))
    with pytest.raises(ReplayRisk):
        led2.purge(2)  # not longer than twice the validity
    led2.register_confirmer(None)  # a second confirmer without a seal on the same ledger
    with pytest.raises(ReplayRisk):
        led2.purge(30)


def test_the_assistant_seals_its_proposals_and_refuses_an_expired_or_altered_confirmation():
    from vyvy_core import acceptance as acc
    from vyvy_core.auth import Policy
    from vyvy_core.llm import Scripted
    from vyvy_core.router import Answer, Assistant

    now, box = _clock(NOW)
    seal = ConfirmationSeal(KEY, 30, now)
    d = acc.fixture()
    ran = []
    a = Assistant(Scripted(lambda m, s: "x"), d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, seal=seal, executor=lambda who, act: ran.append(act) or {"status": "done"})
    proposal = {"action": "task.create", "args": {"title": "Angebot Hoffmann", "due": "2026-12-10", "person": None}}
    sealed = a._finish(acc.ANNA, Answer("needs_confirmation", "Entwurf", proposal=proposal)).proposal
    assert sealed["issued"] and len(sealed["mac"]) == 64
    out = a.confirm(acc.ANNA, sealed, sealed["args"])
    assert out["status"] == "done" and len(ran) == 1
    assert a.confirm(acc.ANNA, sealed, sealed["args"]).get("repeat") is True and len(ran) == 1  # the same confirmation again returns the stored outcome
    box["t"] = NOW + dt.timedelta(hours=2)
    late = a.confirm(acc.ANNA, sealed, sealed["args"])
    assert late["status"] == "refused" and "abgelaufen" in late["message"] and len(ran) == 1
    forged = {**sealed, "args": {**sealed["args"], "title": "Etwas anderes"}}
    assert a.confirm(acc.ANNA, forged, forged["args"])["status"] == "refused" and len(ran) == 1
