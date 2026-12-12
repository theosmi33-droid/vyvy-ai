"""The hardware test package (tools/hardware_testkit.py): readers for the memory modules, honest labels, a report that never claims more than it did."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import hardware_testkit as H  # noqa: E402

DMI = """Memory Device
\tSize: 8192 MB
\tConfigured Memory Speed: 3200 MT/s
Memory Device
\tSize: No Module Installed
\tConfigured Memory Speed: Unknown
Memory Device
\tSize: 8192 MB
\tConfigured Memory Speed: 3200 MT/s
"""


def test_dmidecode_counts_populated_slots_and_speeds():
    r = H.parse_dmidecode(DMI)
    assert r == {"slots": 3, "populated": 2, "speeds_mts": ["3200"]}


def test_wmic_and_system_profiler_readers():
    assert H.parse_wmic("Capacity=8589934592\nConfiguredClockSpeed=2667\nSpeed=2667\nCapacity=8589934592\nConfiguredClockSpeed=2667\nSpeed=2667\n")["populated"] == 2
    r = H.parse_system_profiler("      Size: 16 GB\n      Speed: 6400 MHz\n")
    assert r["populated"] == 1 and "Kanalwahl" in r["note"]


def test_the_labels_never_claim_more_than_the_step_did():
    assert H.label("stand_in", cloud=False, real_step=False) == "SIMULATED"
    assert H.label("real", cloud=True, real_step=True) == "CLOUD_VERIFIED"
    assert H.label("real", cloud=False, real_step=True) == "REAL_HARDWARE_VERIFIED"
    assert "PRODUCT_QUALIFIED" not in {H.label(a, b, c) for a in ("real", "stand_in") for b in (True, False) for c in (True, False)}


def test_the_report_without_a_model_labels_every_stage_and_exercises_no_model():
    rep = H.run()
    assert rep["model_run"] is None and rep["label_of_model_run"] == "NOT_EXERCISED" and rep["machine"]["ram_gb"] is not None
    assert all(s["label"] in ("NOT_EXERCISED", "SIMULATED", "CLOUD_VERIFIED", "REAL_HARDWARE_VERIFIED") for s in rep["e2e"]["stages"])
    assert {s["stage"] for s in rep["e2e"]["stages"] if s["label"] == "NOT_EXERCISED"} == {"installer", "real_model_download", "real_first_chat", "os_lifecycle", "signed_update_real_signature", "consumer_surface"}
