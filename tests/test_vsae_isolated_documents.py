import platform
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from vsae.documents import ingest as ing  # noqa: E402
from vsae.documents.isolated import ingest_isolated  # noqa: E402
from vsae.guard.isolate import IsolatedFailure  # noqa: E402

pytestmark = pytest.mark.skipif(platform.system() == "Windows", reason="POSIX only")


def test_a_text_file_gives_the_same_document_inside_and_outside(tmp_path):
    f = tmp_path / "notiz.md"
    f.write_text("# Titel\n\nErster Absatz.\n\nZweiter Absatz.\n", encoding="utf-8")
    inside = ing.ingest(f)
    outside = ingest_isolated(f)
    isolation = outside.pop("isolation")
    assert outside == inside and isolation["cpu_seconds"] == 30


def test_a_refused_file_is_refused_with_the_reason_from_the_child(tmp_path):
    f = tmp_path / "x.exe"
    f.write_bytes(b"MZ")
    with pytest.raises(IsolatedFailure, match="Unsupported|not supported"):
        ingest_isolated(f)
