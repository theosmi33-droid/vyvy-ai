"""Every adapter release says its own license and keeps the base model's Apache notices.

    python -m pytest tests/test_license_files.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import license_files  # noqa: E402


def test_notice_names_both_licenses_and_the_copyright() -> None:
    text = license_files.NOTICE.format(name="vyvy-1.5b-d0000000a", base="Qwen/Qwen2.5-1.5B-Instruct",
                                       revision="a" * 40)
    assert "Apache License, Version 2.0" in text and "LICENSE-base-model.txt" in text
    assert "AGPL-3.0-only" in text and "LICENSE.txt" in text and "PolyForm" not in text
    assert "Copyright (c) 2026 Vyvy AI" in text
    assert "as required for modifications" not in text


def test_the_release_folder_carries_both_license_texts(tmp_path) -> None:
    import json

    base = tmp_path / "base-license"
    base.write_text("Apache License, Version 2.0 (test text)", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    (out / "manifest.json").write_text(json.dumps({"name": "vyvy-test", "base": "Qwen/Qwen2.5-1.5B-Instruct", "base_revision": "a" * 40}), encoding="utf-8")
    files = {f.name for f in license_files.write(out, download=lambda repo, filename, rev: str(base))}
    assert files == {"LICENSE-base-model.txt", "NOTICE.txt", "LICENSE.txt"}
    assert (out / "LICENSE.txt").read_bytes() == (ROOT / "LICENSE").read_bytes()
