"""VYVY_FREE_COMPUTE_ORCHESTRATOR: a queue of necessary development and benchmark jobs, spread over the free providers that pass the cost guard and the quota ledger.

Job spec (JSON): {"name", "kind", "workflow"/"notebook"..., "params", "needs": {"arch", "min_cores", "min_ram_gb", "providers": [...]}, "depends_on": [job ids], "expected_minutes", "max_attempts"}.
What it does: unique job ids, content key per job (an identical finished job is NOT run again), dependencies between experiments, provider choice (cost guard, then quota, then needs), result import,
controlled retries (never more than `max_attempts`, a failed job is not retried silently), resumption after an interruption (state is a JSON file; running jobs are picked up by their remote id) and a
protocol (`events.jsonl`) of every decision. It starts nothing that is not in the queue: no filler jobs to use up free resources.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Callable

from . import cost_guard, result_importer
from .providers.base import NotAutomatable, Provider
from .quota_manager import Ledger


def job_key(spec: dict) -> str:
    """What the job IS (not its id, not when it was queued): name, kind, workflow, params and needs."""
    doc = {k: spec.get(k) for k in ("name", "kind", "workflow", "notebook", "params", "needs")}
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]


class Orchestrator:
    def __init__(self, root: Path, registry: dict[str, dict], providers: dict[str, Provider], ledger: Ledger, clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc)):
        self.root, self.registry, self.providers, self.ledger, self.clock = root, registry, providers, ledger, clock
        root.mkdir(parents=True, exist_ok=True)
        self.state_file = root / "jobs.json"
        self.jobs: dict[str, dict] = json.loads(self.state_file.read_text(encoding="utf-8")) if self.state_file.exists() else {}

    # --- persistence and protocol
    def _save(self) -> None:
        self.state_file.write_text(json.dumps(self.jobs, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    def _log(self, job_id: str, event: str, **kw) -> None:
        with (self.root / "events.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": self.clock().isoformat(), "job": job_id, "event": event, **kw}, ensure_ascii=False) + "\n")

    # --- queue
    def enqueue(self, spec: dict) -> str:
        key = job_key(spec)
        for j in self.jobs.values():
            if j["key"] == key and j["state"] in ("queued", "running", "succeeded"):
                self._log(j["id"], "deduplicated", key=key)
                return j["id"]
        job_id = f"J{len(self.jobs) + 1:05d}-{key[:8]}"
        self.jobs[job_id] = {**spec, "id": job_id, "key": key, "state": "queued", "attempts": 0, "max_attempts": spec.get("max_attempts", 2), "provider_used": None, "remote_id": None, "error": None}
        self._log(job_id, "queued", key=key)
        self._save()
        return job_id

    def _deps_done(self, job: dict) -> bool:
        return all(self.jobs.get(d, {}).get("state") == "succeeded" for d in job.get("depends_on", []))

    def choose(self, job: dict) -> tuple[str | None, str]:
        """First allowed provider that passes cost guard, needs, the provider's own check and the quota ledger."""
        why: list[str] = []
        named = job.get("needs", {}).get("providers")
        for name in named or [n for n, p in self.providers.items() if not p.manual]:  # a manual provider (a person starts the notebook) only when the job names it
            prov = self.providers.get(name)
            if prov is None:
                why.append(f"{name}: kein Adapter")
                continue
            try:
                cost_guard.check_job({**job, "provider": name}, self.registry)
            except cost_guard.CostRefused as e:
                why.append(str(e))
                continue
            ok, r = prov.can_run(job)
            if not ok:
                why.append(f"{name}: {r}")
                continue
            ok, r = self.ledger.can_start(name, job.get("expected_minutes", 30), self.clock())
            if not ok:
                why.append(r)
                continue
            return name, "ok"
        return None, "; ".join(why) or "kein Anbieter"

    # --- one pass
    def step(self, store: Path) -> dict:
        """Advance every job by at most one state. Returns counts for the protocol."""
        n = {"started": 0, "finished": 0, "failed": 0, "waiting": 0, "manual": 0}
        for job in self.jobs.values():
            if job["state"] == "running":
                prov = self.providers[job["provider_used"]]
                st = prov.status(job["remote_id"])
                if st == "succeeded":
                    files = prov.fetch(job["remote_id"], self.root / "downloads" / job["id"])
                    imp = result_importer.import_dir(self.root / "downloads" / job["id"], store)
                    self.ledger.finish(job["id"], self.clock())
                    job.update(state="succeeded", files=len(files), imported=imp["stored"])
                    self._log(job["id"], "succeeded", stored=imp["stored"], duplicates=imp["skipped_duplicates"], invalid=imp["invalid"])
                    n["finished"] += 1
                elif st == "failed":
                    self.ledger.finish(job["id"], self.clock())
                    self._fail(job, "Anbieter meldet Fehlschlag")
                    n["failed"] += 1
            elif job["state"] == "queued":
                if not self._deps_done(job):
                    n["waiting"] += 1
                    continue
                name, why = self.choose(job)
                if name is None:
                    job["error"] = why
                    self._log(job["id"], "no_provider", reason=why)
                    n["waiting"] += 1
                    continue
                try:
                    self.ledger.start(job["id"], name, job.get("expected_minutes", 30), self.clock())
                    job["attempts"] += 1
                    job["remote_id"] = self.providers[name].submit(job)
                    job.update(state="running", provider_used=name, error=None)
                    self._log(job["id"], "started", provider=name, remote=job["remote_id"])
                    n["started"] += 1
                except NotAutomatable as e:
                    self.ledger.finish(job["id"], self.clock())
                    job.update(state="manual", provider_used=name, error=str(e))
                    self._log(job["id"], "manual", provider=name, instruction=str(e))
                    n["manual"] += 1
                except Exception as e:  # a failed start is an attempt, never silent
                    self.ledger.finish(job["id"], self.clock())
                    self._fail(job, f"Start: {e}")
                    n["failed"] += 1
        self._save()
        return n

    def _fail(self, job: dict, reason: str) -> None:
        job["error"] = reason
        if job["attempts"] < job["max_attempts"]:
            job["state"] = "queued"
            self._log(job["id"], "retry", reason=reason, attempt=job["attempts"])
        else:
            job["state"] = "failed"
            self._log(job["id"], "failed", reason=reason)
