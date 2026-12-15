"""`tools/readiness_update.py`: a measurement enters the release register under rules; nothing is raised automatically."""

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import compliance_check as cc  # noqa: E402
import readiness_update as ru  # noqa: E402


@pytest.fixture
def reg():
    return json.loads((ROOT / "core" / "release_readiness.json").read_text(encoding="utf-8"))


def test_the_register_is_schema_2_and_passes_its_own_check(reg):
    assert reg["schema"] == 2 and cc.check_readiness(reg) == []
    assert all(q["evidence_class"] in cc.EVIDENCE_CLASSES and q["checked_commit"] and q["measures"] and q["owner"] for q in reg["items"])


def test_no_item_claims_more_than_a_hosted_runner_can_show(reg):
    assert not [q["dod"] for q in reg["items"] if q["evidence_class"] in ("REAL_HARDWARE_VERIFIED", "PRODUCT_QUALIFIED")]
    assert not [q["dod"] for q in reg["items"] if q["status"] == "VERIFIED"]


def test_a_record_changes_the_tracking_fields_and_never_the_status(reg):
    before = copy.deepcopy(reg)
    out = ru.record(reg, 4, evidence_class="CLOUD_VERIFIED", commit="abcdef1", runs=[1234567], platform="Windows (x86_64)", measures="Server 3900 MB")
    new = next(q for q in out["items"] if q["dod"] == 4)
    assert new["checked_commit"] == "abcdef1" and 1234567 in new["runs"] and new["measures"] == "Server 3900 MB"
    assert new["status"] == next(q for q in before["items"] if q["dod"] == 4)["status"]
    assert reg == before  # the input is not changed in place


def test_a_run_alone_never_raises_to_hardware_or_product_qualification(reg):
    for cls in ("REAL_HARDWARE_VERIFIED", "PRODUCT_QUALIFIED"):
        with pytest.raises(ValueError, match="confirmed-by"):
            ru.record(reg, 4, evidence_class=cls, commit="abcdef1", runs=[1], platform="x", measures="x")
    with pytest.raises(ValueError, match="Auditor|uditor"):
        ru.record(reg, 16, evidence_class="PRODUCT_QUALIFIED", commit="abcdef1", runs=[1], platform="x", measures="x", confirmed_by="Name", owner="Session")


def test_a_cloud_claim_needs_a_run_and_a_real_commit(reg):
    item = next(q for q in reg["items"] if q["dod"] == 14)
    assert not item["runs"]
    with pytest.raises(ValueError, match="Lauf"):
        ru.record(reg, 14, evidence_class="CLOUD_VERIFIED", commit="abcdef1", runs=[], platform="x", measures="x")
    with pytest.raises(ValueError, match="checked_commit"):
        ru.record(reg, 4, evidence_class="CLOUD_VERIFIED", commit="main", runs=[1], platform="x", measures="x")


def test_propose_prints_the_command_and_writes_nothing(tmp_path):
    report = {"verified": True, "cloud": True, "steps": [{"step": "a", "ok": True}], "platform": "Windows-11", "machine": "AMD64", "profile": "edge-4gb/main/x", "start_to_first_answer_s": 5.5,
              "restart_to_normal_s": 2.0, "server_memory_after_first_chat_mb": 3700.0, "start_check": {"ok": True}}
    text = ru.propose(report, 13, "999999", "abcdef1")
    assert "--class CLOUD_VERIFIED" in text and "--run 999999" in text and "3700.0 MB" in text
    report["cloud"] = False
    assert "braucht --confirmed-by" in ru.propose(report, 13, None, None)
