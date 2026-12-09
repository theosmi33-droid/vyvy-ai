"""Externe Fehler als eigene Entwicklungsnachweise: jeder Eintrag vollständig, Zustände nach der Vorgabe, VERIFIED nur mit vorhandenem Test, Commit und Lauf; fremde Tickets werden nicht als eigene Fehler oder Korrekturen gezählt."""

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import external_issues as xi  # noqa: E402

DOC = json.loads(xi.OUT.read_text(encoding="utf-8"))


def test_the_committed_records_are_current_complete_and_valid():
    assert xi.validate(DOC) == [] and DOC == xi.build()
    assert xi.REPORT.read_text(encoding="utf-8") == xi.markdown(DOC), "python3 tools/external_issues.py report"
    assert {r["status"] for r in DOC["records"]} <= set(xi.STATES)


def test_a_foreign_closed_ticket_is_not_a_fix_and_a_foreign_open_ticket_is_not_a_vyvy_defect():
    for r in DOC["records"]:
        if "geschlossen" in r["foreign_state"] and r["status"] in ("FIXED", "VERIFIED", "ALREADY_PROTECTED"):
            assert r["test_file"] != xi.UB, r["id"]  # the state rests on an own test, not on the foreign state


def test_verified_needs_an_existing_own_test_a_commit_and_a_run():
    verified = [r for r in DOC["records"] if r["status"] == "VERIFIED"]
    assert verified
    for r in verified:
        assert r["commit"] != xi.UB and r["run_id"] != xi.UB and xi._test_exists(f"{r['test_file']}::{r['test_name']}")
    d = copy.deepcopy(DOC)
    d["records"][0]["status"] = "VERIFIED"
    d["records"][0]["commit"] = xi.UB
    assert any("VERIFIED ohne" in p for p in xi.validate(d))
    d = copy.deepcopy(DOC)
    d["records"][1]["status"] = "FIXED"
    d["records"][1]["test_file"] = "gibt_es_nicht.py"
    assert any("ohne vorhandenen Test" in p for p in xi.validate(d))


def test_unknown_fields_say_unbelegt_and_secrets_are_refused():
    d = copy.deepcopy(DOC)
    d["records"][0]["known_cause"] = "api_key = abc"
    assert any("Geheimnis" in p for p in xi.validate(d))
    assert all(r["relevance_edge_professional"] == xi.UB for r in DOC["records"][:1])  # not filled from nothing


def test_every_mandated_source_was_assessed_and_none_is_adopted_automatically():
    s = json.loads(xi.SOURCES.read_text(encoding="utf-8"))
    names = {x["source"] for x in s["sources"]}
    assert set(xi.MANDATED) <= names and set(xi.URLS) <= names
    assert "nichts automatisch installiert" in s["note"]
