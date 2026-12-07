import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import docling_mem as dm  # noqa: E402


def test_module_imports_without_docling_and_parses_arguments():
    with pytest.raises(SystemExit):
        dm.main(["run"])  # missing required arguments, nothing heavy is imported


def test_make_writes_a_pdf_when_reportlab_is_present(tmp_path):
    pytest.importorskip("reportlab")
    out = tmp_path / "s.pdf"
    dm.make(3, str(out))
    assert out.read_bytes().startswith(b"%PDF") and out.read_bytes().count(b"/Type /Page\n") + out.read_bytes().count(b"/Type /Page ") >= 1
