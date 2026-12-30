"""Durable bookkeeping of the teacher synthesis: every answered work package reaches the disk before the next one starts.

Why. Two rounds (2026-11-28 and 2026-12-03-c00) ran into the 240-minute kernel limit and delivered nothing, because synthesize.py wrote its
files only at the end. Now the candidates, the checked sentences and a progress file are appended after every package of a few requests
(each append is flushed and fsynced, the progress file is replaced atomically), so a kernel that dies leaves what it had finished, and a
restarted script with the same round and seed carries on at the first unanswered request without asking again and without duplicates.

What is NOT claimed: that Kaggle keeps /kaggle/working after a killed kernel. That is measured, not assumed: tools/collect.py tries to
download these files from a failed kernel and writes down what came back.

Files in the output folder:
  synth_progress.json     round, seed, planned and answered requests per teacher, counters, time of the last update
  synth_candidates.jsonl  every new (not yet seen) candidate sentence, as the teacher wrote it
  synth_kept.jsonl        candidates the blind check confirmed
  synth_dropped.jsonl     candidates the blind check did not confirm (never used for training)
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

PACKAGE_REQUESTS = 24
SCHEMA = 1


def key_of(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


def _append(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a line cut off by a kill: that package is asked again
    return out


class Journal:
    def __init__(self, out: Path, meta: dict) -> None:
        """meta identifies the run: round, seed and the planned request counts per teacher; a progress file of another run is set aside."""
        self.out, self.meta = out, meta
        out.mkdir(parents=True, exist_ok=True)
        self.progress_path = out / "synth_progress.json"
        self.candidates_path, self.kept_path, self.dropped_path = out / "synth_candidates.jsonl", out / "synth_kept.jsonl", out / "synth_dropped.jsonl"
        self.resumed = False
        self.answered: dict[str, int] = {}
        old = json.loads(self.progress_path.read_text(encoding="utf-8")) if self.progress_path.exists() else None
        if old and old.get("schema") == SCHEMA and old.get("meta") == meta:
            self.resumed = True
            self.answered = dict(old.get("answered", {}))
        else:
            stamp = time.strftime("%Y%m%dT%H%M%S")
            for p in (self.progress_path, self.candidates_path, self.kept_path, self.dropped_path):
                if p.exists():
                    p.rename(p.with_name(p.name + f".stale-{stamp}"))
        self.candidates = _read(self.candidates_path)
        self.kept, self.dropped = _read(self.kept_path), _read(self.dropped_path)
        self.seen = {key_of(c["text"]) for c in self.candidates}
        self.checked = {key_of(r["text"]) for r in self.kept + self.dropped}
        self.started = time.time()
        self._save()

    def answered_requests(self, teacher: str) -> int:
        return int(self.answered.get(teacher, 0))

    def add_candidates(self, rows: list[dict]) -> list[dict]:
        """Rows whose sentence has not been seen yet; they are on disk when this returns."""
        new = []
        for r in rows:
            k = key_of(r["text"])
            if k and k not in self.seen:
                self.seen.add(k)
                new.append(r)
        _append(self.candidates_path, new)
        self.candidates += new
        return new

    def pending(self) -> list[dict]:
        """Candidates that are on disk and not checked yet (after a kill between writing and checking, or Phi-4 sentences waiting for Qwen)."""
        return [c for c in self.candidates if key_of(c["text"]) not in self.checked]

    def add_checked(self, kept: list[dict], dropped: list[dict]) -> None:
        _append(self.kept_path, kept)
        _append(self.dropped_path, dropped)
        self.kept += kept
        self.dropped += dropped
        self.checked |= {key_of(r["text"]) for r in kept + dropped}
        self._save()

    def package_done(self, teacher: str, answered: int) -> None:
        self.answered[teacher] = answered
        self._save()

    def _save(self) -> None:
        doc = {"schema": SCHEMA, "meta": self.meta, "answered": self.answered, "candidates": len(self.candidates), "kept": len(self.kept),
               "dropped": len(self.dropped), "pending_check": len(self.candidates) - len(self.checked & self.seen),
               "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "seconds_this_session": round(time.time() - self.started)}
        tmp = self.progress_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        with tmp.open("r+b") as f:  # Windows synchronisiert nur eine zum Schreiben geöffnete Datei
            os.fsync(f.fileno())
        os.replace(tmp, self.progress_path)

    def write_final(self) -> Path:
        """synth.jsonl (what import_synth reads) from the kept sentences; written last and atomically."""
        target = self.out / "synth.jsonl"
        tmp = target.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self.kept), encoding="utf-8")
        os.replace(tmp, target)
        return target


def packages(requests: list, size: int = PACKAGE_REQUESTS, start: int = 0):
    """(first index, slice) of consecutive work packages from request `start` on."""
    for i in range(start, len(requests), size):
        yield i, requests[i:i + size]
