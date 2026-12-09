#!/usr/bin/env python3
"""Bot commits only for real changes: a state file whose only differences to the committed one are counters, time stamps and checksums of derived reports is not committed (it is re-derived by the next run).
Used by the research controller before its state commit: `python tools/state_commit_gate.py research/state.json` prints `volatile` (exit 1) or `meaningful` (exit 0). A new file or an unreadable one counts as meaningful.
Dispatching work is never gated: the claim must reach main."""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

VOLATILE_KEYS = {"rev", "checksums", "checked_at", "last_heartbeat", "last_heartbeat_commit", "updated", "generated", "timestamp"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$")


def normalise(obj):
    if isinstance(obj, dict):
        return {k: normalise(v) for k, v in obj.items() if k not in VOLATILE_KEYS}
    if isinstance(obj, list):
        return [normalise(v) for v in obj]
    if isinstance(obj, str) and ISO.match(obj):
        return "<zeit>"
    return obj


LIVENESS_HOURS = 6  # the same period as research_controller.HEARTBEAT_COMMIT_HOURS: one committed heartbeat per period keeps idle_audit and the dashboard from reporting a stalled controller


def meaningful(old: dict | None, new: dict, now: dt.datetime | None = None) -> bool:
    if old is None or normalise(old) != normalise(new):
        return True
    try:
        last = dt.datetime.fromisoformat(str(old.get("last_heartbeat_commit")).replace("Z", "+00:00"))
    except ValueError:
        return True  # no committed heartbeat to measure against: commit
    return (now or dt.datetime.now(dt.timezone.utc)) - last >= dt.timedelta(hours=LIVENESS_HOURS)


def main(argv: list[str]) -> int:
    path = Path(argv[1])
    try:
        new = json.loads(path.read_text(encoding="utf-8"))
        old_text = subprocess.run(["git", "show", f"HEAD:{argv[1]}"], capture_output=True, text=True, check=True).stdout
        old = json.loads(old_text)
    except (OSError, ValueError, subprocess.CalledProcessError):
        print("meaningful")
        return 0
    if meaningful(old, new):
        print("meaningful")
        return 0
    print("volatile")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
