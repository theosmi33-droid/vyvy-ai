import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import train_quality  # noqa: E402


def test_report_counts_distinct_lines_and_hard_phrasings(tmp_path):
    rows = [{"text": "Zeig die Termine", "intent": "a"}, {"text": "zeig die termine!", "intent": "a"},
            {"text": "Nicht die Aufgaben, nee, die Termine bitte zeigen heute morgen und übermorgen noch dazu", "intent": "a"},
            {"text": "Hallo", "intent": "unknown"}]
    (tmp_path / "x.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    a = train_quality.analyse(tmp_path, overlay={})
    assert a["lines"] == 4 and a["per_intent"]["a"]["distinct"] == 2 and a["duplicate_share"] == 0.25
    assert a["per_intent"]["a"]["negation_share"] == 0.5 and a["per_intent"]["a"]["long_share"] == 0.5
    assert "Not measured here" in train_quality.markdown(a)
