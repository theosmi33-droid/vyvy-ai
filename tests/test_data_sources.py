"""Datenquellenregister: keine Quelle ohne Lizenz, Revision und Rolle; Trainingsquellen nur mit erlaubter Lizenz und ohne Zugangsbedingung; share-alike-Quellen nie im Training."""

from __future__ import annotations

import json
from pathlib import Path

REG = json.loads((Path(__file__).resolve().parent.parent / "research" / "data_sources.json").read_text(encoding="utf-8"))
ROLES = set(REG["roles"])
TRAINING_LICENSES = {"CC-BY-4.0", "Apache-2.0", "MIT"}


def test_every_source_names_license_revision_role_and_use():
    assert len({s["id"] for s in REG["sources"]}) == len(REG["sources"])
    for s in REG["sources"]:
        assert s["license"] and s["revision"] and s["use"], s["id"]
        assert set(s["role"].split("+")) <= ROLES, s["id"]


def test_a_training_source_has_an_allowed_license_and_no_access_terms():
    for s in REG["sources"]:
        if "TRAIN_INPUT" in s["role"].split("+"):
            assert s["license"] in TRAINING_LICENSES and not s["gated"], s["id"]


def test_a_share_alike_source_is_never_training_input_and_a_gated_one_is_blocked():
    for s in REG["sources"]:
        if "SA" in s["license"].split("-"):
            assert "TRAIN_INPUT" not in s["role"], s["id"]
        if s["gated"]:
            assert s["role"] == "BLOCKED", s["id"]
