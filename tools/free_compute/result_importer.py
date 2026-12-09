"""Imports the `summary.json` files of finished jobs into the result store: every record is validated against the common schema, stored once per content key (an identical experiment is not stored twice, a
later measurement replaces an earlier one only when it carries a later time), and raw data stays next to it, separate from the summaries. Nothing here reads a secret or the network."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from tools.benchmark import schema  # the package root is the repository


def known_keys(store: Path) -> set[str]:
    return {p.stem for p in (store / "summary").glob("*.json")} if (store / "summary").exists() else set()


def import_dir(src: Path, store: Path) -> dict:
    """Validate and store every record below `src`. Returns {"stored": [...], "skipped_duplicates": [...], "invalid": [(file, reason), ...]}."""
    (store / "summary").mkdir(parents=True, exist_ok=True)
    (store / "raw").mkdir(parents=True, exist_ok=True)
    res: dict = {"stored": [], "skipped_duplicates": [], "invalid": []}
    for f in sorted(src.rglob("summary.json")):
        try:
            recs = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(recs, list):
                raise schema.SchemaError("Liste von Datensätzen erwartet")
            for rec in recs:
                schema.validate(rec)
        except (ValueError, OSError) as e:
            res["invalid"].append((str(f), str(e)))
            continue
        for rec in recs:
            key = schema.content_key(rec)
            dest = store / "summary" / f"{key}.json"
            if dest.exists() and json.loads(dest.read_text(encoding="utf-8")).get("measured_at", "") >= (rec.get("measured_at") or ""):
                res["skipped_duplicates"].append(key)
                continue
            dest.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            res["stored"].append(key)
        raw = f.with_name("raw.jsonl")
        if raw.exists():
            shutil.copyfile(raw, store / "raw" / f"{recs[0]['experiment_id'] if recs else f.parent.name}.jsonl")
    return res
