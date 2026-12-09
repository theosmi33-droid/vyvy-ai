"""CircleCI: the free plan needs no payment card and gives Linux x86 and Arm resource classes, but the account and the project connection are made by the owner (research/FREE_COMPUTE_REGISTRY.md).
Until the registry shows this provider as available, the cost guard refuses it, so this adapter is only the place where a later `circleci` integration goes."""

from __future__ import annotations

from pathlib import Path

from .base import NotAutomatable, Provider


class CircleCIProvider(Provider):
    name = "circleci"

    def can_run(self, job: dict) -> tuple[bool, str]:
        return False, "Konto und Projektverbindung fehlen (Handlung des Eigentümers)"

    def submit(self, job: dict) -> str:
        raise NotAutomatable("CircleCI ist nicht eingerichtet")

    def status(self, remote_id: str) -> str:
        return "unknown"

    def fetch(self, remote_id: str, dest: Path) -> list[Path]:
        return []
