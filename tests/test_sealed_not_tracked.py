"""Versiegelte Abnahmegruppen dürfen nie versioniert sein, bevor die Konfiguration eingefroren wird. Anlass 08.12.2026: `git add research` nahm die ungeöffneten Gruppen G, H und I mit auf (Commit 0709cc4, öffentliches Repository)."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_nothing_under_the_sealed_directory_is_tracked_and_the_directory_is_ignored():
    tracked = subprocess.run(["git", "ls-files", "research/acceptance/sealed"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert tracked == []
    ignored = subprocess.run(["git", "check-ignore", "-q", "research/acceptance/sealed/author_X.json"], cwd=ROOT)
    assert ignored.returncode == 0
