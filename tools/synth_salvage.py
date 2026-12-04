"""Take what a failed teacher kernel had already finished.

training/synthesize.py (through training/synth_journal.py) appends every checked sentence to synth_kept.jsonl and keeps synth_progress.json after
each package of requests. When the kernel ends in an error (time limit, runner loss), Collect asks Kaggle for these two files; if they came back,
this module turns them into the folder import_synth.py reads (synth.jsonl and a manifest marked partial). Whether Kaggle keeps the files of a
cut-off kernel is not assumed: the caller reports what came back, including nothing.
"""

from __future__ import annotations

import json
from pathlib import Path


def salvage(folder: Path, script_sha256: str, teacher: dict) -> dict | None:
    """Write synth.jsonl and synth_manifest.json into the folder from the journal files; None when there is nothing to take."""
    kept_path, progress_path = folder / "synth_kept.jsonl", folder / "synth_progress.json"
    if not kept_path.exists() or not progress_path.exists():
        return None
    rows = []
    for line in kept_path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # the last line may be cut off mid-write
    if not rows:
        return None
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
    meta = progress.get("meta", {})
    (folder / "synth.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    intents = sorted({r["intent"] for r in rows})
    manifest = {**teacher, "script_sha256": script_sha256, "round": meta.get("round", "manual"), "seed": meta.get("seed"),
                "requests": sum(meta.get("planned", {}).values()), "requests_answered": sum(progress.get("answered", {}).values()),
                "partial": True, "time_boxed": True, "kept": len(rows), "generated": progress.get("candidates"),
                "dropped_by_verification": progress.get("dropped"), "min_agree": meta.get("min_agree"),
                "per_intent": {i: sum(r["intent"] == i for r in rows) for i in intents}, "journal_updated_at": progress.get("updated_at")}
    (folder / "synth_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return manifest
