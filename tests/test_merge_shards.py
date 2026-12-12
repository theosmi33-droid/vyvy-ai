"""merge_shards: Teilmengen einer Suite werden zusammengeführt, Doppelte und fehlende Teilmengen werden gemeldet."""

from __future__ import annotations

import json

from tools import merge_shards as M


def put(d, name, cases):
    (d / name).write_text(json.dumps(cases), encoding="utf-8")


def rec(ok=True, crit=False):
    return [{"ok": ok, "critical": crit}]


def test_shards_are_merged_per_suite_and_totalled(tmp_path):
    put(tmp_path, "cases-human-0.json", {"H1": rec(), "H2": rec(False)})
    put(tmp_path, "cases-human-1.json", {"H3": rec(), "H4": rec(crit=True)})
    put(tmp_path, "cases-lab-0.json", {"L1": rec()})
    res = M.merge(list(tmp_path.glob("*.json")))
    assert set(res) == {"human", "lab"} and sorted(res["human"]["cases"]) == ["H1", "H2", "H3", "H4"] and res["human"]["shards"] == [0, 1]
    assert M.totals(res["human"]["cases"]) == {"cases": 4, "ok": 3, "critical": 1}


def test_a_duplicate_case_and_a_missing_shard_fail_the_run(tmp_path):
    put(tmp_path, "cases-human-0.json", {"H1": rec()})
    put(tmp_path, "cases-human-1.json", {"H1": rec()})
    assert M.merge(list(tmp_path.glob("*.json")))["human"]["duplicates"] == ["H1"]
    assert M.main([str(tmp_path), "--out", str(tmp_path / "o")]) == 1
    (tmp_path / "cases-human-1.json").unlink()
    assert M.main([str(tmp_path), "--out", str(tmp_path / "o2"), "--expect-shards", "2"]) == 1  # shard 1 is missing
    assert M.main([str(tmp_path), "--out", str(tmp_path / "o3"), "--expect-shards", "1"]) == 0
