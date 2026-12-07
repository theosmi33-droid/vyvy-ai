import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import vision_bench as vb  # noqa: E402


def test_euro_format():
    assert vb.euro(1234.5) == "1.234,50"
    assert vb.euro(80.0) == "80,00"


def test_field_check_requires_whole_token():
    assert vb.field_ok('{"rechnungsnummer": "RE-2026-1234"}', "rechnungsnummer", "RE-2026-1234")
    assert not vb.field_ok("RE-2026-12345", "rechnungsnummer", "RE-2026-1234")
    assert vb.field_ok("brutto 1.190,00", "brutto", "1.190,00")
    assert not vb.field_ok("brutto 11.190,00", "brutto", "1.190,00")
    assert not vb.field_ok("brutto 1190.00", "brutto", "1.190,00")


def test_amount_by_value_accepts_missing_thousands_dot_only():
    assert vb.amount_value_ok("5368,32", "5.368,32")
    assert not vb.amount_value_ok("5368,33", "5.368,32")


def test_hard_scan_variants_are_produced_with_exact_truth(tmp_path):
    import json

    import pytest

    pytest.importorskip("PIL")
    truth = vb.make(str(tmp_path), 10, 3, vb.BASE_VARIANTS + vb.HARD_VARIANTS)
    assert {t["variant"] for t in truth} == set(vb.BASE_VARIANTS + vb.HARD_VARIANTS)
    assert all((tmp_path / t["file"]).exists() for t in truth) and json.loads((tmp_path / "truth.json").read_text())[0]["brutto"]
