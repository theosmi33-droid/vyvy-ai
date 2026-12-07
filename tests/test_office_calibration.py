import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import office_calibration as oc  # noqa: E402
from vyvy_core import acceptance as acc  # noqa: E402


def test_deterministic_and_contains_the_formats_the_product_needs():
    a, b = oc.generate(3, 120), oc.generate(3, 120)
    assert a == b and a != oc.generate(4, 120)
    assert "Werkzeug: {" in a and "€" in a and "Rechnung RE-" in a and "Frist beträgt" in a
    for line in a.splitlines():
        if line.startswith("Werkzeug: "):
            assert json.loads(line[len("Werkzeug: "):])["tool"]


def test_no_acceptance_phrasing_is_in_the_calibration_text():
    text = oc.generate(7, 2000).lower()
    sealed = json.loads(acc.SEALED_FILE.read_text(encoding="utf-8"))["cases"]
    phrasings = [u for _, ph in acc.TASKS for u in ph] + [u for v in sealed.values() for u in v]
    assert [p for p in phrasings if p.lower() in text] == []
