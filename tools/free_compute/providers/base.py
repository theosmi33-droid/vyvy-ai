"""The interface every platform adapter implements, so that a new provider needs no change in the orchestrator. The adapters hold no state and no secret: they build commands and read answers; the command
runner is injected (a real subprocess in operation, a fake in tests) and credentials come only from the environment of the process that runs them."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

Run = Callable[[list[str]], tuple[int, str]]
STATES = ("queued", "running", "succeeded", "failed", "manual", "unknown")


def subprocess_run(argv: list[str]) -> tuple[int, str]:
    done = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    return done.returncode, done.stdout + (done.stderr if done.returncode else "")


class NotAutomatable(Exception):
    """The platform has no allowed way to start this job without a person (a prepared file is written instead)."""


class Provider:
    name = "base"
    manual = False  # True: a person must start the job; the orchestrator never picks such a provider on its own

    def __init__(self, run: Run = subprocess_run):
        self.run = run

    def can_run(self, job: dict) -> tuple[bool, str]:
        raise NotImplementedError

    def submit(self, job: dict) -> str:
        """Start the job; the remote identifier."""
        raise NotImplementedError

    def status(self, remote_id: str) -> str:
        """One of STATES."""
        raise NotImplementedError

    def fetch(self, remote_id: str, dest: Path) -> list[Path]:
        """Download the result files into dest; the files."""
        raise NotImplementedError
