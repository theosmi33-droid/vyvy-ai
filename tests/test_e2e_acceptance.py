"""The end-to-end walk through the product mechanics (tools/e2e_acceptance.py): every stage with a stand-in passes, the stages that need the real model, the installer or other systems stay NOT_EXERCISED, and the verdict never says ready."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import e2e_acceptance as E  # noqa: E402


def test_the_mechanics_fit_together_and_the_report_never_claims_the_product_is_ready():
    rep = E.run()
    assert rep["failed"] == [] and rep["exercised"] == 8 and rep["ready"] is False and rep["not_exercised"] == len(E.NOT_EXERCISED)
    by = {s["stage"]: s for s in rep["stages"]}
    assert by["work_task"]["note"]["path"] == "cycle" and by["first_chat"]["note"]["path"] == "established"
    assert by["failed_update_and_rollback"]["note"]["store_clean"] is True
    assert all(s["status"] == "NOT_EXERCISED" for s in rep["stages"] if s["stage"] in dict(E.NOT_EXERCISED))
