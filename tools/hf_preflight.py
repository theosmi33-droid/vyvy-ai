#!/usr/bin/env python3
"""Pre-check before any download from Hugging Face: what would come down, and does it fit?

Rules: a pinned revision (a 40-character commit) and an explicit allow_patterns list are mandatory; a pattern that matches every file is refused;
the size of the files the patterns select is summed from the repository listing BEFORE anything is fetched and compared with disk, RAM and the
byte budget of the task. A missing measure (None) is a refusal, never a silent pass. Costs: this tool only ever plans free transfers; a plan that
needs a paid resource is refused by the caller with `paid=True`.

    plan = plan_download(siblings, ["*.json", "LICENSE"], free_disk=..., byte_budget=...)
    if not plan["ok"]: raise SystemExit(plan["why"])
"""

from __future__ import annotations

import fnmatch
import re

SHA = re.compile(r"^[0-9a-f]{40}$")
META_PATTERNS = ["*.json", "*.md", "*.txt", "LICENSE*", "*.py", "tokenizer*", "*.jinja", "*.model"]  # never *.safetensors, never *.gguf


def selected(siblings: list[dict], patterns: list[str]) -> list[dict]:
    return [s for s in siblings if any(fnmatch.fnmatch(s["rfilename"], p) for p in patterns)]


def plan_download(siblings: list[dict], patterns: list[str], *, revision: str, free_disk: int | None, byte_budget: int | None,
                  free_ram: int | None = None, need_ram: int = 0, paid: bool = False, margin: float = 1.15) -> dict:
    """Decide before the transfer. `margin` covers partial files and the second copy a conversion may need."""
    why: list[str] = []
    if not SHA.match(revision or ""):
        why.append("revision is not a pinned commit (40 hex characters)")
    if not patterns or any(p.strip() in ("", "*", "**", "*.*") for p in patterns):
        why.append("allow_patterns missing or matches every file")
    files = selected(siblings, patterns) if patterns else []
    total = sum(f.get("size") or 0 for f in files)
    if patterns and not files:
        why.append("no file matches the patterns")
    if paid:
        why.append("the plan needs a paid resource")
    for label, have, need in (("disk", free_disk, int(total * margin)), ("byte budget", byte_budget, total), ("RAM", free_ram, need_ram)):
        if label == "RAM" and need_ram == 0:
            continue
        if have is None:
            why.append(f"{label} unknown: refused before the download")
        elif need > have:
            why.append(f"{label}: needs {need / 1e9:.2f} GB, available {have / 1e9:.2f} GB")
    return {"ok": not why, "why": "; ".join(why), "files": [f["rfilename"] for f in files], "bytes": total, "revision": revision, "patterns": patterns}
