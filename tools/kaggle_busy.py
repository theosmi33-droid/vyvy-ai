#!/usr/bin/env python3
"""List kernels of this Kaggle account that are running or queued right now.

`kaggle kernels list --mine` has no status column, so every kernel's latest run
is asked with `kaggle kernels status`. Covers all projects on the account, not
only Vyvy's kernels. Prints one kernel ref per line; nothing means the GPU is free.

    python tools/kaggle_busy.py              # every running or queued kernel
    python tools/kaggle_busy.py --slots      # exit 0 while a session slot is free (fewer than MAX_BATCH_GPU_SESSIONS run)

Kaggle allows two batch (Save & Run All) GPU sessions at the same time per account
(announcement: https://www.kaggle.com/general/105509). The research lanes use the
second slot while the product loop's training holds the first; every other gate
keeps the old rule "a running kernel blocks".
"""

from __future__ import annotations

import csv
import io
import subprocess
import sys
from collections.abc import Callable


MAX_BATCH_GPU_SESSIONS = 2


def slot_free(running: list[str], limit: int = MAX_BATCH_GPU_SESSIONS) -> bool:
    """True while fewer kernels run or queue than the account may hold at once."""
    return len(running) < limit


def kaggle(*args: str) -> str:
    done = subprocess.run(["kaggle", *args], capture_output=True, text=True)
    return done.stdout + done.stderr


def state_of(status_text: str) -> str:
    """RUNNING, QUEUED, COMPLETE, FAILED, CANCELLED or UNKNOWN from the words of `kaggle kernels status`."""
    s = status_text.lower()
    for word, name in (("running", "RUNNING"), ("queued", "QUEUED"), ("cancel", "CANCELLED"), ("error", "FAILED"), ("fail", "FAILED"), ("complete", "COMPLETE")):
        if word in s:
            return name
    return "UNKNOWN"


def sessions(listing: str, status: Callable[[str], str]) -> list[dict]:
    """Every kernel of the account with its latest session state; a kernel whose state could not be read is UNKNOWN, never RUNNING or free."""
    out = []
    for row in csv.DictReader(io.StringIO(listing)):
        ref = row.get("ref")
        if not ref:
            continue
        try:
            out.append({"ref": ref, "state": state_of(status(ref))})
        except Exception as exc:  # noqa: BLE001  (one unreadable kernel must not blind the whole picture)
            out.append({"ref": ref, "state": "UNKNOWN", "error": type(exc).__name__})
    return out


def busy(listing: str, status: Callable[[str], str]) -> list[str]:
    refs = [row["ref"] for row in csv.DictReader(io.StringIO(listing)) if row.get("ref")]
    out = []
    for ref in refs:
        s = status(ref).lower()
        if "running" in s or "queued" in s:
            out.append(ref)
    return out


def main() -> int:
    slots = "--slots" in sys.argv[1:]
    listing = kaggle("kernels", "list", "--mine", "--page-size", "50", "-v")
    running = busy(listing, lambda r: kaggle("kernels", "status", r))
    if slots:
        for ref in running:
            print(ref)
        return 0 if slot_free(running) else 1
    for ref in running:
        print(ref)
    return 0


if __name__ == "__main__":
    sys.exit(main())
