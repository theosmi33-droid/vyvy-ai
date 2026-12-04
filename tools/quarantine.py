"""Training lines that sit within 0.8 of a question of the contract 2 development, reserve, decision or shadow sets: kept in their files, not trained on.

The files in data/train/ are never edited (history stays, the loop's fingerprints do not move). A line named in data/train/quarantine_c2_sets.json is
skipped by every loader and every count: train_lora.load_rows (and with it the MicroMoE trainer and the teacher scoring), train_coverage.counts and
train_quality.analyse. An entry carries the SHA-256 of the normalised text; if a line changed since, the loaders stop and say so instead of skipping the
wrong line. The file is written by `python tools/check_c2_sets_leak.py --write-quarantine` from the pairs the check finds and reviewed like data.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "train" / "quarantine_c2_sets.json"


def text_sha(text: str) -> str:
    norm = " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def load(path: Path | None = None) -> dict[tuple[str, int], str]:
    """(file name, line number) -> SHA-256 of the normalised text."""
    path = path or PATH
    if not path.exists():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {(e["file"], int(e["line"])): e["text_sha256"] for e in doc.get("lines", [])}


def excluded(quarantine: dict[tuple[str, int], str], file: str, no: int, row: dict) -> bool:
    """True when this line is quarantined. Stops if the line is named but its text changed."""
    sha = quarantine.get((file, no))
    if sha is None:
        return False
    if sha != text_sha(row.get("text", "")):
        raise SystemExit(f"{file}:{no}: data/train/quarantine_c2_sets.json is out of date for this line; "
                         "run python tools/check_c2_sets_leak.py --write-quarantine and review the change")
    return True
