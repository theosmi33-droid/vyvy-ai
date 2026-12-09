"""DS-05: Aufbewahrung begrenzt, Löschung möglich. Ledger der Idempotenz: abgeschlossene Ergebnisse verfallen nach einer Frist, unklare Aktionen nie; ein Bestand ohne Zeitspalte wird nicht überraschend geleert."""

import datetime as dt
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core.auth import Ledger, SqliteLedgerStore  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)


def _run():
    return {"status": "done", "id": 1}


def test_finished_outcomes_expire_after_the_window_and_unclear_ones_never(tmp_path):
    db = tmp_path / "ledger.db"
    led = Ledger(store=SqliteLedgerStore(db))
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
    assert Ledger().purge(30) == 0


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
