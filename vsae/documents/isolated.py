"""Read a document in an isolated child process (vsae.guard.isolate) and validate what comes back before anything uses it."""

from __future__ import annotations

from pathlib import Path

from vsae.guard.isolate import IsolatedFailure, Limits, run_isolated

from . import schema
from .ingest import Unsupported


def ingest_isolated(path: Path, locale: str = "de-DE", limits: Limits | None = None) -> dict:
    """Same result as ingest.ingest, produced outside this process. A refused file raises Unsupported with the child's reason; a crashed,
    over-limit or lying child raises IsolatedFailure; an answer that is not a valid document is refused."""
    answer = run_isolated("vsae.documents.ingest:ingest_path", {"path": str(path), "locale": locale}, limits or Limits(cpu_seconds=30, wall_seconds=90))
    doc = answer["result"]
    errors = schema.validate(doc)
    if errors:
        raise IsolatedFailure("the isolated reader returned an invalid document", "; ".join(errors[:3]))
    doc["isolation"] = answer["enforced"]
    return doc


__all__ = ["ingest_isolated", "IsolatedFailure", "Unsupported", "Limits"]
