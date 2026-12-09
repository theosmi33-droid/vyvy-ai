"""GitHub Actions on a public repository: the standard runners are free and unlimited there (research/FREE_COMPUTE_REGISTRY.md). A job names a workflow of this repository and its inputs; the runner label is
checked against the list of free standard runners before anything is dispatched. The dispatch command is injected: in this repository's operation it is the owner's dispatch command, which checks
for leaks and holds the token; the default `gh workflow run` is for a clone with its own login."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..cost_guard import CostRefused, check_runner_label
from .base import Provider, Run, subprocess_run

_INPUT = re.compile(r"^[A-Za-z0-9._/=,:+ -]{0,200}$")
_NAME = re.compile(r"^[a-z0-9_]{1,60}$")
_WORKFLOW = re.compile(r"^[A-Za-z0-9._-]+\.yml$")


class GitHubProvider(Provider):
    name = "github-actions"

    def __init__(self, run: Run = subprocess_run, dispatch_cmd: list[str] | None = None, repo: str | None = None):
        super().__init__(run)
        self.dispatch_cmd = dispatch_cmd or ["gh", "workflow", "run"]
        self.repo = repo

    def can_run(self, job: dict) -> tuple[bool, str]:
        if not _WORKFLOW.match(job.get("workflow", "")):
            return False, "Arbeitsablauf fehlt oder ist ungültig"
        try:
            for label in job.get("runners", []):
                check_runner_label(label)
        except CostRefused as e:
            return False, str(e)
        return True, "ok"

    def submit(self, job: dict) -> str:
        argv = [*self.dispatch_cmd, job["workflow"]]
        for k, v in sorted(job.get("params", {}).items()):
            if not _NAME.match(k) or not _INPUT.match(str(v)):
                raise ValueError(f"Eingabe nicht zulässig: {k}")
            argv += ["-f", f"{k}={v}"]
        rc, out = self.run(argv)
        m = re.search(r"/actions/runs/(\d+)", out)
        if rc != 0 or not m:
            raise RuntimeError(f"Start fehlgeschlagen: {out.strip()[:200]}")
        return m.group(1)

    def status(self, remote_id: str) -> str:
        argv = ["gh", "run", "view", remote_id, "--json", "status,conclusion"] + (["--repo", self.repo] if self.repo else [])
        rc, out = self.run(argv)
        if rc != 0:
            return "unknown"
        try:
            d = json.loads(out)
        except ValueError:
            return "unknown"
        if d.get("status") != "completed":
            return "queued" if d.get("status") in ("queued", "waiting", "pending", "requested") else "running"
        return "succeeded" if d.get("conclusion") == "success" else "failed"

    def fetch(self, remote_id: str, dest: Path) -> list[Path]:
        dest.mkdir(parents=True, exist_ok=True)
        rc, out = self.run(["gh", "run", "download", remote_id, "-D", str(dest)] + (["--repo", self.repo] if self.repo else []))
        if rc != 0:
            raise RuntimeError(f"Download fehlgeschlagen: {out.strip()[:200]}")
        return sorted(p for p in dest.rglob("*") if p.is_file())
