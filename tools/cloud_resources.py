#!/usr/bin/env python3
"""Cloud Resource Manager: what each free provider can do, what is known about its quota, and where a task may run.

One table of facts per provider (hardware, limits, allowed ways to start work, supported kinds of work) and one
choice function. Quota is taken from the provider only where the provider reports it (Kaggle); everything else
stays "unknown" and is never replaced by a guess: an unknown quota never starts unattended GPU work.

    python tools/cloud_resources.py        # print the table (facts only, no network)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quota_plan  # noqa: E402

#: Facts. "checked" is the day the statement was read at its source; a statement without a source is not here.
PROVIDERS: dict[str, dict] = {
    "kaggle": {
        "kind": "gpu", "gpu": "NVIDIA Tesla T4 (one or two per kernel)", "vram_gb": 15, "ram_gb": 29, "session_max_h": 12,
        "quota": "reported by the Kaggle API (kaggle quota): total and used GPU minutes of the week, refresh Saturday 00:00 UTC",
        "unattended": True,
        "mechanisms": ["kaggle kernels push through the official API or CLI (script kernel, private)"],
        "supports": ["pytorch", "transformers", "peft", "bitsandbytes", "llama.cpp conversion on a CPU runner"],
        "source": "tools/quota_guard.py (Kaggle quota API); kernel limit 12 h per session; machine as pushed by tools/kaggle_job.py",
        "checked": "2026-12-04",
    },
    "colab": {
        "kind": "gpu", "gpu": "typically a T4, not guaranteed", "vram_gb": 15, "ram_gb": None, "session_max_h": 12,
        "quota": "unknown: Colab does not publish its limits and they change over time; there is no API for the free tier's balance",
        "unattended": "unverified",
        "mechanisms": ["a notebook started by a person in the Colab UI (interactive, always allowed)",
                       "the official Colab CLI with application default credentials (used by the product loop for 1.5B; "
                       "not listed among the prohibited activities, but Colab 'prioritizes interactive compute' and may end "
                       "free sessions at any time; the research lane does not use it)"],
        "prohibited_free_tier": ["remote control such as SSH shells or remote desktops", "bypassing the notebook UI to interact "
                                 "primarily via a web UI", "distributed computing workers", "multiple accounts to work around limits",
                                 "mining, torrents, proxies, denial of service, password cracking"],
        "supports": ["pytorch", "transformers", "peft"],
        "source": "https://research.google.com/colaboratory/faq.html (Which activities are restricted in Colab?; How long can "
                  "notebooks run), read 2026-12-04",
        "checked": "2026-12-04",
    },
    "github-actions": {
        "kind": "cpu", "gpu": None, "vram_gb": 0, "ram_gb": 16, "cpus": 4, "session_max_h": 6,
        "quota": "no billing used; public repository", "unattended": True,
        "mechanisms": ["workflow_dispatch from a workflow (GITHUB_TOKEN dispatches are allowed; pushes by it start nothing)"],
        "supports": ["llama.cpp CPU", "tokenizers", "tests", "quantisation", "reports"],
        "source": ".github/workflows/*.yml; 4 vCPU hosted runner as measured in research/results machine info",
        "checked": "2026-12-04",
    },
}


def snapshot(kaggle: dict | None, loop_open: bool, loop_reserve_min: float = 0.0, kaggle_busy: bool = False, reserved: float = 0.0) -> dict:
    """The facts plus what is known right now. kaggle = {"used", "total"} minutes or None when the API did not answer."""
    snap = json.loads(json.dumps(PROVIDERS))
    k = snap["kaggle"]
    if kaggle is None:
        k["free_min"] = None
        k["available"] = "unknown"
    else:
        free = quota_plan.free_minutes(kaggle["total"], kaggle["used"], reserved)
        keep = quota_plan.effective_loop_reserve(free, loop_reserve_min, loop_open, False)  # the loop's reserve counts only while the week can still pay a round of it
        k["free_min"] = max(0.0, free - keep)
        k["available"] = "busy" if kaggle_busy else ("yes" if k["free_min"] > 0 else "no quota")
    snap["colab"]["free_min"] = None
    snap["colab"]["available"] = "unknown"
    snap["github-actions"]["free_min"] = None
    snap["github-actions"]["available"] = "yes"
    return snap


def choose(task: dict, snap: dict) -> tuple[str | None, str, str]:
    """(provider, mode, reason). mode: "dispatch" (the controller starts it), "notebook" (a person starts a prepared
    notebook), or "none" (nowhere now; the reason says why and the controller takes the next task)."""
    if not task["kind"].startswith("gpu"):
        return "github-actions", "dispatch", "CPU task"
    if task["kind"] == "gpu_tpu":  # the TPU has its own weekly quota, read by the TPU worker before it pushes anything
        return "kaggle", "dispatch", "TPU task: its own quota is checked by the worker"
    need_gb = task.get("needs", {}).get("vram_gb", 0)
    allowed = task.get("providers", ["kaggle"])
    why: list[str] = []
    k = snap["kaggle"]
    if "kaggle" in allowed:
        if need_gb > k["vram_gb"]:
            why.append(f"kaggle: needs {need_gb} GB VRAM, T4 has {k['vram_gb']}")
        elif k["free_min"] is None:
            why.append("kaggle: quota unknown")
        elif k["available"] == "busy":
            why.append("kaggle: a kernel of the account is running")
        elif k["free_min"] < task.get("need_min", task.get("est_gpu_minutes", 0)):
            why.append(f"kaggle: {k['free_min']:.0f} min free, {task.get('need_min', task.get('est_gpu_minutes', 0))} needed")
        else:
            return "kaggle", "dispatch", f"{k['free_min']:.0f} min free"
    if "colab" in allowed and task.get("notebook_ok", True) and need_gb <= snap["colab"]["vram_gb"]:
        return "colab", "notebook", "; ".join(why + ["colab: quota unknown, a person starts the prepared notebook"])
    return None, "none", "; ".join(why) or "no provider allowed for this task"


def main() -> int:
    for name, p in PROVIDERS.items():
        print(f"{name}: {p['kind']}, gpu={p['gpu']}, vram={p['vram_gb']} GB, session max {p['session_max_h']} h, unattended={p['unattended']}")
        print(f"   quota: {p['quota']}\n   source: {p['source']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
