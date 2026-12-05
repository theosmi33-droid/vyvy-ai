#!/usr/bin/env python3
"""One read of the cloud resources, with the time it was read and the way it was read. Written into research/state.json as `cloud` by the controller.

Kaggle: weekly GPU and TPU quota (`kaggle quota` / quota_view), every kernel with its latest session state (RUNNING, QUEUED, COMPLETE, FAILED, CANCELLED, UNKNOWN).
The number of batch sessions the account may hold is a plan value (2, from kaggle.com/general/105509), not a measurement: `observed_running_max` counts the
largest number of kernels seen RUNNING at the same moment; only when it reaches 2 is the limit confirmed by what happened.
GitHub: runs in progress or queued, by workflow, through tools/gh_api.py (gh, else REST).
Whatever could not be read says UNKNOWN with the reason; nothing is filled in.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

PLAN_SESSION_LIMIT = 2  # plan value, see the module text


def iso(now: dt.datetime) -> str:
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def kaggle_quotas() -> dict:
    """GPU and TPU quota in minutes. A missing TPU block is "no TPU quota reported", not zero."""
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi

        api = KaggleApi()
        api.authenticate()
        r = api.quota_view()
        out: dict = {"state": "READ", "refresh": r.quota_refresh_time.isoformat() if r.quota_refresh_time else None}
        for name, q in (("gpu", r.gpu_quota), ("tpu", r.tpu_quota)):
            out[name] = None if q is None else {"used_min": round(q.time_used.total_seconds() / 60, 1), "total_min": round(q.total_time_allowed.total_seconds() / 60, 1)}
        return out
    except Exception as exc:  # noqa: BLE001  (every failure is UNKNOWN, and no GPU job starts on a guess)
        return {"state": "UNKNOWN", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def kaggle_sessions() -> dict:
    import kaggle_busy

    try:
        listing = kaggle_busy.kaggle("kernels", "list", "--mine", "--page-size", "50", "-v")
        if not listing.lstrip().startswith("ref"):
            return {"state": "UNKNOWN", "error": "kernel list not read"}
        rows = kaggle_busy.sessions(listing, lambda r: kaggle_busy.kaggle("kernels", "status", r))
        return {"state": "READ", "kernels": rows}
    except Exception as exc:  # noqa: BLE001
        return {"state": "UNKNOWN", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def github_runs() -> dict:
    import gh_api

    got = gh_api.runs(None, 50)
    if got is None:
        return {"state": "UNKNOWN", "error": "no route to the GitHub API answered"}
    active: dict[str, int] = {}
    for r in got:
        if r["status"] in ("in_progress", "queued"):
            key = (r["name"] or "?").split(" ")[0]
            active[key] = active.get(key, 0) + 1
    return {"state": "READ", "active_by_workflow": active, "active_total": sum(active.values())}


def snapshot(now: dt.datetime, before: dict | None = None, kaggle: bool = True) -> dict:
    """The cloud block of the state. `before` is the previous block (it carries observed_running_max forward)."""
    before = before or {}
    k = {"state": "UNKNOWN", "error": "not asked"}
    if kaggle:
        q, s = kaggle_quotas(), kaggle_sessions()
        running = [x["ref"] for x in s.get("kernels", []) if x["state"] == "RUNNING"]
        queued = [x["ref"] for x in s.get("kernels", []) if x["state"] == "QUEUED"]
        seen = max(int((before.get("kaggle") or {}).get("observed_running_max", 0)), len(running))
        k = {"state": "READ" if s["state"] == "READ" else "UNKNOWN", "quota": q, "sessions": s, "running": running, "queued": queued,
             "slots_taken": len(running) + len(queued) if s["state"] == "READ" else None, "session_limit_plan": PLAN_SESSION_LIMIT,
             "session_limit_confirmed": seen >= PLAN_SESSION_LIMIT, "observed_running_max": seen, "checked_at": iso(now)}
    return {"kaggle": k, "github": {**github_runs(), "checked_at": iso(now)},
            "colab": {"state": "UNKNOWN", "why": "no unattended access; a person starts a prepared notebook", "checked_at": iso(now)}}


def main() -> int:
    import json

    print(json.dumps(snapshot(dt.datetime.now(dt.timezone.utc)), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
