"""Bot-Commits nur bei echter Änderung: Zähler, Zeitstempel und Prüfsummen allein sind keine."""

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import state_commit_gate as g  # noqa: E402

OLD = {"last_heartbeat_commit": "2026-12-09T09:00:00Z", "rev": 271, "mode": "auto", "champion": {"label": "a"}, "quota": {"used": 10, "checked_at": "2026-12-09T09:48:21Z"}, "last_heartbeat": "2026-12-09T09:48:21Z", "checksums": {"x": "1"}, "queue": ["T-1"]}


def test_counters_timestamps_and_checksums_alone_are_not_a_change():
    new = {**OLD, "rev": 272, "quota": {"used": 10, "checked_at": "2026-12-09T09:49:36Z"}, "last_heartbeat": "2026-12-09T09:49:36Z", "checksums": {"x": "2"}}
    soon = dt.datetime(2026, 12, 9, 10, 0, tzinfo=dt.timezone.utc)
    assert g.meaningful(OLD, new, soon) is False


def test_a_real_difference_is_a_change():
    assert g.meaningful(OLD, {**OLD, "queue": ["T-1", "T-2"]}) is True
    assert g.meaningful(OLD, {**OLD, "champion": {"label": "b"}}) is True
    assert g.meaningful(OLD, {**OLD, "quota": {"used": 11, "checked_at": "2026-12-09T09:48:21Z"}}) is True
    assert g.meaningful(None, OLD) is True


def test_one_committed_heartbeat_per_period_stays_so_the_controller_is_not_reported_stalled():
    new = {**OLD, "rev": 272}
    assert g.meaningful(OLD, new, dt.datetime(2026, 12, 9, 15, 1, tzinfo=dt.timezone.utc)) is True
    assert g.meaningful(OLD, new, dt.datetime(2026, 12, 9, 14, 59, tzinfo=dt.timezone.utc)) is False
    assert g.meaningful({**OLD, "last_heartbeat_commit": None}, new) is True
