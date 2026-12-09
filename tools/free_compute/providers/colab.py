"""Google Colab: no official way to start a notebook without a person is used (research/cloud/colab-terms.md: interactive compute is always allowed; no remote control, no keep-alive, no second account).
This adapter therefore never starts anything: it writes the prepared notebook for a person to open, and its status is always `manual`. A manual sign-in must not block other work, so the orchestrator
takes the next job."""

from __future__ import annotations

import shutil
from pathlib import Path

from .base import NotAutomatable, Provider


class ColabProvider(Provider):
    name = "colab"
    manual = True

    def __init__(self, notebook: Path, out_dir: Path):
        super().__init__()
        self.notebook = notebook
        self.out_dir = out_dir

    def can_run(self, job: dict) -> tuple[bool, str]:
        return (True, "Notebook wird bereitgestellt, eine Person startet es") if job.get("kind") == "benchmark" else (False, "nur Benchmark-Notebooks vorbereitet")

    def submit(self, job: dict) -> str:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        target = self.out_dir / f"{job['id']}.ipynb"
        shutil.copyfile(self.notebook, target)
        raise NotAutomatable(f"manuell: {target} in Colab öffnen (Laufzeit: CPU), alle Zellen ausführen, results.zip unter {self.out_dir} ablegen")

    def status(self, remote_id: str) -> str:
        return "manual"

    def fetch(self, remote_id: str, dest: Path) -> list[Path]:
        return sorted(p for p in dest.glob("*.json") if p.is_file()) if dest.exists() else []
