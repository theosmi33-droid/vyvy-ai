#!/usr/bin/env python3
"""Einstieg des Containers: startet Modellserver und Dienst wie `tools/live/live.py start` und bleibt im Vordergrund, bis der Container ein Ende verlangt (SIGTERM) oder einer der beiden stirbt.

Beim Ende werden beide beendet und die Slots gelöscht (live.stop); ein sterbender Prozess beendet den Container mit Exit 1, damit der Orchestrator ihn neu startet statt einen halben Dienst weiterlaufen zu lassen."""

from __future__ import annotations

import os
import signal
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
sys.path.insert(0, str(ROOT))
import live  # noqa: E402


def halten(ende: threading.Event, pruefe_alle_s: float = 2.0) -> int:
    """Bleibt, bis `ende` gesetzt ist (0) oder ein Prozess nicht mehr lebt (1)."""
    extern = bool(os.environ.get("VYVY_EXTERN"))
    while not ende.wait(pruefe_alle_s):
        if not live.lebt(live.HOME / "dienst.pid") or (not extern and not live.lebt(live.HOME / "modell.pid")):
            print("Ein Prozess ist beendet; der Container endet.", file=sys.stderr, flush=True)
            return 1
    return 0


def main() -> int:
    ende = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: ende.set())
    rc = live.start()
    if rc != 0:
        live.stop()
        return rc
    rc = halten(ende)
    live.stop()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
