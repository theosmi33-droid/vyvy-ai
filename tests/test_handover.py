"""The handover document must not drift away from the code: thresholds, profile targets and key references are checked against their sources."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import quant_gate as g  # noqa: E402

DOC = (ROOT / "docs" / "EXECUTOR_HANDOVER.md").read_text(encoding="utf-8")


def test_every_gate_threshold_in_the_code_appears_in_the_document():
    for level in ("safe", "usable"):
        for v in (*g.LIMITS[level].values(), *g.TAIL_LIMITS[level].values()):
            shown = (f"{v * 100:g} %" if v >= 0.9 or v in (0.02, 0.05) and v == g.LIMITS[level]["delta_bpc_rel"] else f"{v:.2f}".replace(".", ",")).replace(".", ",")
            assert shown in DOC.replace("0,02 ", "0,02 ") or str(v).replace(".", ",") in DOC, (level, v, shown)


def test_profile_budgets_and_speed_floor_match_the_document():
    p = json.loads((ROOT / "core" / "profiles.json").read_text(encoding="utf-8"))["profiles"]
    assert f"{int(p['edge-4gb']['ai_budget_gb'] * 1e9):,}".replace(",", ".") in DOC and f"{int(p['professional-8gb']['ai_budget_gb'] * 1e9):,}".replace(",", ".") in DOC
    assert f"{p['edge-4gb']['min_tokens_per_s']} ausgegebene" in DOC


def test_pointers_exist_and_the_partner_brand_is_absent():
    assert "docs/EXECUTOR_HANDOVER.md" in (ROOT / "CLAUDE.md").read_text(encoding="utf-8") and "docs/EXECUTOR_HANDOVER.md" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert ("kuka" + "nilea") not in DOC.lower() and ("ku" + "k vyvy") not in DOC.lower()
    for section in ("Wozu es Vyvy gibt", "Verbindliche Entscheidungen", "Qualitätstore", "Stand und nächste Arbeit", "Arbeitsregeln", "Lehren", "Wiederanlauf"):
        assert section in DOC
