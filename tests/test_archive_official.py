"""The archive of the official fallback files is a separate run that never touches the verified own files."""

import hashlib
import json
from pathlib import Path

from tools import archive_artifacts as A
from vyvy_core import operating_profile as op


def _archive(tmp_path: Path) -> Path:
    f = tmp_path / "official" / "p" / "x.gguf"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"abc")
    man = {"schema": 1, "entries": [{"kind": "official-model", "profile": "p", "path": "official/p/x.gguf", "bytes": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}]}
    (tmp_path / "ARCHIVE_MANIFEST.json").write_text(json.dumps(man))
    return tmp_path


def test_an_official_only_archive_is_valid_only_in_the_official_only_mode(tmp_path):
    doc = op.load()
    d = _archive(tmp_path)
    assert A.verify(d, doc, official_only=True) == []
    assert any("eigene Datei nicht im Archiv" in b for b in A.verify(d, doc))  # the normal mode still demands the own files


def test_the_official_only_fetch_does_not_touch_the_own_files_or_the_sources(monkeypatch, tmp_path):
    doc = op.load()
    calls = []
    monkeypatch.setattr(A, "gh", lambda *a: calls.append(a))
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(SystemExit("no fetch in this test")))
    monkeypatch.setattr(A, "plan", lambda d, r: {"models": [{"run": "1", "profile": "p", "artifact": "a", "file": "f", "sha256": "0"}], "official_files": [], "runtimes": [{"repo": "o/r", "commit": "c" * 40, "profiles": ["p"]}]})
    man = A.fetch(tmp_path, doc, only_official=True)
    assert calls == [] and man["entries"] == []  # nothing of the own files, no source tarball
