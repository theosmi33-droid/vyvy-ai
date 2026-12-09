"""Blacksmith: excluded. The terms ask for a payment method at set-up and, per the vendor's support as quoted by a third party, a job that exceeds the free pool keeps running and is billed (research/
FREE_COMPUTE_REGISTRY.md). Both break the zero-cost rule, so this adapter can never run a job; it exists so that the refusal is explicit and documented in one place."""

from __future__ import annotations

from pathlib import Path

from .base import NotAutomatable, Provider


class BlacksmithProvider(Provider):
    name = "blacksmith"

    def can_run(self, job: dict) -> tuple[bool, str]:
        return False, "ausgeschlossen: Zahlungsmittel nötig, Überziehung des Gratis-Pools wird berechnet"

    def submit(self, job: dict) -> str:
        raise NotAutomatable("Blacksmith ist ausgeschlossen")

    def status(self, remote_id: str) -> str:
        return "unknown"

    def fetch(self, remote_id: str, dest: Path) -> list[Path]:
        return []
