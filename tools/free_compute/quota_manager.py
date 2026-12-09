"""Quotas of the free providers as a ledger. Every started job is entered with provider, start and the minutes it is expected to use; `can_start` answers whether a provider still has room (concurrency,
a weekly or monthly minute budget) and says why not. A provider whose quota is not published has `minutes_per_period: None`: it is then limited by concurrency only and never counted as having unused
hours. When a budget is used up the provider is closed for the rest of the period; no other account, no workaround.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

#: provider -> {"max_concurrent": int, "minutes_per_period": float|None, "period_days": int}; values come from the verified registry, not from this file's defaults
DEFAULT_LIMITS: dict[str, dict] = {}


class Ledger:
    def __init__(self, path: Path | None = None, limits: dict[str, dict] | None = None):
        self.path = path
        self.limits = limits if limits is not None else DEFAULT_LIMITS
        self.entries: list[dict] = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else []

    def _save(self) -> None:
        if self.path:
            self.path.write_text(json.dumps(self.entries, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def running(self, provider: str) -> int:
        return sum(1 for e in self.entries if e["provider"] == provider and e.get("end") is None)

    def used_minutes(self, provider: str, now: dt.datetime) -> float:
        days = self.limits.get(provider, {}).get("period_days", 7)
        since = now - dt.timedelta(days=days)
        total = 0.0
        for e in self.entries:
            if e["provider"] != provider:
                continue
            start = dt.datetime.fromisoformat(e["start"])
            if start < since:
                continue
            total += e["minutes"] if e.get("end") else e["expected_minutes"]
        return total

    def can_start(self, provider: str, expected_minutes: float, now: dt.datetime) -> tuple[bool, str]:
        lim = self.limits.get(provider)
        if lim is None:
            return False, f"{provider}: keine Grenzen im Verzeichnis (Anbieter nicht freigegeben)"
        if self.running(provider) >= lim["max_concurrent"]:
            return False, f"{provider}: {lim['max_concurrent']} gleichzeitige Jobs erreicht"
        budget = lim.get("minutes_per_period")
        if budget is not None and self.used_minutes(provider, now) + expected_minutes > budget:
            return False, f"{provider}: Kontingent {budget:.0f} min je {lim['period_days']} Tage ausgeschöpft"
        return True, "frei"

    def start(self, job_id: str, provider: str, expected_minutes: float, now: dt.datetime) -> None:
        ok, why = self.can_start(provider, expected_minutes, now)
        if not ok:
            raise RuntimeError(why)
        self.entries.append({"job": job_id, "provider": provider, "start": now.isoformat(), "expected_minutes": expected_minutes, "end": None, "minutes": None})
        self._save()

    def finish(self, job_id: str, now: dt.datetime) -> None:
        for e in self.entries:
            if e["job"] == job_id and e.get("end") is None:
                e["end"] = now.isoformat()
                e["minutes"] = round((now - dt.datetime.fromisoformat(e["start"])).total_seconds() / 60, 2)
        self._save()
