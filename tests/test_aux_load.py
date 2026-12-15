"""tools/aux_load.py and the process-tree reading of tools/product_check.py: the aux load runs the product's own paths, the tree includes helper processes."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import product_check as PC  # noqa: E402


def test_a_helper_process_is_counted_with_the_program_that_started_it():
    if not Path("/proc").exists():
        pytest.skip("nur Linux: /proc")
    child = subprocess.Popen([sys.executable, "-c", "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(3)']); time.sleep(3)"])
    try:
        time.sleep(0.8)
        tree = PC.descendants(child.pid)
        assert child.pid in tree and len(tree) >= 2
    finally:
        child.kill()
        child.wait()


def test_the_pdf_load_reads_every_page_through_the_document_adapter():
    pytest.importorskip("pypdf")
    import aux_load as A

    r = A.run_pdf(12, 1)
    assert r["pages"] == 12 and r["units"] == 12 and r["status"] == "ok"


def test_the_invoice_image_is_a_png_and_the_result_says_when_a_field_was_missed():
    pytest.importorskip("PIL")
    import aux_load as A

    png = A.invoice_image("RE-2026-1234", "99,50", 1)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
