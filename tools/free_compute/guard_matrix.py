#!/usr/bin/env python3
"""The first job of a matrix workflow: refuses the run when any runner label could cost money, otherwise prints the matrix for the next job. It checks the label against the list of free standard runners
(cost_guard.GITHUB_FREE_LABELS) and the provider `github-actions` against the verified directory (research/free_compute_registry.json).

    python tools/free_compute/guard_matrix.py '[{"name":"arm64-linux","runner":"ubuntu-24.04-arm","flags":"-DGGML_NATIVE=ON"}]'   # prints {"include": [...]} or exits 1
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.free_compute import cost_guard, registry  # noqa: E402

_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
_FLAGS = re.compile(r"^(?:-D[A-Za-z0-9_]+=[A-Za-z0-9_./-]+)(?: -D[A-Za-z0-9_]+=[A-Za-z0-9_./-]+)*$")


def guard(entries: list[dict]) -> dict:
    """The matrix {"include": [...]} when every entry is free and well-formed; cost_guard.CostRefused or ValueError otherwise."""
    cost_guard.check_provider(registry.for_guard(registry.load())["github-actions"])
    if not entries or len(entries) > 12:
        raise ValueError("zwischen 1 und 12 Runner-Einträge erwartet")
    seen = set()
    for e in entries:
        if set(e) - {"name", "runner", "flags"} or not _NAME.match(str(e.get("name", ""))) or e["name"] in seen:
            raise ValueError(f"Eintrag ungültig oder doppelt: {e.get('name')!r}")
        seen.add(e["name"])
        cost_guard.check_runner_label(e.get("runner", ""))
        if e.get("flags") and not _FLAGS.match(e["flags"]):
            raise ValueError(f"CMake-Optionen nicht zulässig bei {e['name']}")
    return {"include": entries}


def main(argv: list[str]) -> int:
    try:
        print(json.dumps(guard(json.loads(argv[0])), ensure_ascii=False))
    except (cost_guard.CostRefused, ValueError, IndexError, json.JSONDecodeError) as e:
        print(f"abgewiesen: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
