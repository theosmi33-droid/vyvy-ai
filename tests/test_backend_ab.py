"""Backend-A/B: Ausgaben von llama-bench lesen, ABBA-Mittel und Änderung je Fadenzahl."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import backend_ab as ba  # noqa: E402


def test_rows_are_read_out_of_noisy_output_and_the_abba_mean_gives_the_change(monkeypatch):
    assert ba.parse_rows("log [x\n" + json.dumps([{"avg_ts": 20.5}]) + "\n" + json.dumps([{"avg_ts": 30.0}]))[1]["avg_ts"] == 30.0
    values = {("A", "tg"): [20.0, 22.0], ("B", "tg"): [30.0, 30.0], ("A", "pp"): [100.0, 100.0], ("B", "pp"): [90.0, 90.0]}
    seq = []

    def fake(binary, model, threads, reps=3):
        who = "A" if binary == "a" else "B"
        seq.append(who)
        return {"tg": values[(who, "tg")][len(seq) % 2], "pp": values[(who, "pp")][0]}

    monkeypatch.setattr(ba, "bench", fake)
    r = ba.abba("a", "b", "m", [2])
    assert seq == ["A", "B", "B", "A"]
    assert r["threads"]["2"]["tg"]["B"] == 30.0 and r["threads"]["2"]["tg"]["change_percent"] > 40 and r["threads"]["2"]["pp"]["change_percent"] == -10.0
