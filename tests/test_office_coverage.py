"""Abdeckung der Büroaufgaben: das Register stimmt mit dem Code überein und behauptet weder eine Quote noch die Gleichwertigkeit mit einem Frontier-Modell ohne Beleg."""

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import office_coverage as oc  # noqa: E402

DOC = oc.load()


def test_the_register_matches_the_code_and_the_report_is_current():
    assert oc.check(DOC) == []
    assert (Path(__file__).resolve().parent.parent / "research" / "reports" / "CLOUD_REPLACEMENT.md").read_text(encoding="utf-8") == oc.markdown(DOC), "python3 tools/office_coverage.py report"


def test_the_quota_is_not_proven_and_the_ten_task_kinds_are_listed():
    assert DOC["target"]["claim_status"] == "nicht belegt" and len(DOC["categories"]) == 10
    d = copy.deepcopy(DOC)
    d["target"]["claim_status"] = "belegt"
    assert any("Quote ohne Kundenbeleg" in p for p in oc.check(d))


def test_a_claim_of_equivalence_a_missing_tool_and_an_unnamed_gap_are_caught():
    d = copy.deepcopy(DOC)
    d["categories"][0]["result"] = "gleichwertig mit ChatGPT"
    d["categories"][1]["tools"] = ["gibt_es_nicht"]
    d["categories"][2]["gaps"] = []
    bad = " ".join(oc.check(d))
    assert "Gleichwertigkeitsbehauptung" in bad and "Werkzeug gibt_es_nicht fehlt" in bad and "keine offenen Punkte" in bad


def test_the_honest_gaps_stay_in_the_register():
    states = {c["id"]: c["state"] for c in DOC["categories"]}
    assert states["text_editing"] == "offen" and states["partner_workflows"] == "offen" and states["offers_invoices"] == "teilweise"
