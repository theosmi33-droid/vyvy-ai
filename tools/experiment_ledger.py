#!/usr/bin/env python3
"""The machine-readable experiment ledger (research/experiments.json) and its tools.

One record per experiment: id, hypothesis, priority, expected_gain, provider, hardware, model_hash, runtime_commit, params, depends_on, status, run_id, started, ended, quality, performance, peak_ram_mb, artifacts,
decision, reason. Status: QUEUED, RUNNING, COMPLETED, QUALIFIED, REJECTED, BLOCKED, FAILED_INFRASTRUCTURE, DEFERRED. The configuration hash (workflow, params, provider, hardware class, model hash, runtime commit)
identifies an identical experiment: a second record with the same hash is refused unless the first one ended in FAILED_INFRASTRUCTURE (a defect of the runner, not an answer). The Markdown view
research/EXPERIMENT_LEDGER.md is generated from the JSON.

    python tools/experiment_ledger.py check            # schema, unique ids and hashes, dependencies exist
    python tools/experiment_ledger.py next             # QUEUED experiments whose dependencies are done, by priority, with the dispatch command
    python tools/experiment_ledger.py render           # rewrites research/EXPERIMENT_LEDGER.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "research" / "experiments.json"
VIEW = ROOT / "research" / "EXPERIMENT_LEDGER.md"
STATUSES = ("QUEUED", "RUNNING", "COMPLETED", "QUALIFIED", "REJECTED", "BLOCKED", "FAILED_INFRASTRUCTURE", "DEFERRED")
DONE = ("COMPLETED", "QUALIFIED", "REJECTED")
REQUIRED = ("id", "hypothesis", "status")
HASH_FIELDS = ("workflow", "params", "provider", "hardware", "model_hash", "runtime_commit", "commit")  # the code version is part of the configuration: the same run on a new commit is a new experiment


def config_hash(rec: dict) -> str:
    doc = {k: rec.get(k) for k in HASH_FIELDS}
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def load(path: Path = FILE) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save(recs: list[dict], path: Path = FILE) -> None:
    path.write_text(json.dumps(recs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def problems(recs: list[dict]) -> list[str]:
    out: list[str] = []
    ids = [r.get("id") for r in recs]
    for r in recs:
        for k in REQUIRED:
            if not r.get(k):
                out.append(f"{r.get('id')}: field {k} missing")
        if r.get("status") not in STATUSES:
            out.append(f"{r.get('id')}: unknown status {r.get('status')}")
        for d in r.get("depends_on", []):
            if d not in ids:
                out.append(f"{r.get('id')}: depends on unknown {d}")
        if r.get("status") in ("QUALIFIED", "REJECTED", "DEFERRED", "BLOCKED") and not r.get("reason"):
            out.append(f"{r.get('id')}: decision without a reason")
    if len(ids) != len(set(ids)):
        out.append("duplicate ids")
    seen: dict[str, str] = {}
    for r in recs:
        if not r.get("workflow"):
            continue  # a decision record without a run has no configuration to compare
        h = config_hash(r)
        if h in seen and r.get("status") != "FAILED_INFRASTRUCTURE" and seen[h][1] != "FAILED_INFRASTRUCTURE":
            out.append(f"{r['id']}: same configuration as {seen[h][0]} (hash {h}): no new run without a new hypothesis")
        seen[h] = (r["id"], r.get("status"))
    return out


def runnable(recs: list[dict]) -> list[dict]:
    done = {r["id"] for r in recs if r.get("status") in DONE}
    q = [r for r in recs if r.get("status") == "QUEUED" and all(d in done for d in r.get("depends_on", []))]
    return sorted(q, key=lambda r: (r.get("priority", 9), r["id"]))


def dispatch_command(rec: dict) -> str:
    args = " ".join(f"-f {k}={v}" for k, v in (rec.get("params") or {}).items())
    return f"dispatch {rec['workflow']} {args}".strip()  # the owner's own dispatch command takes this line; the tool never starts anything itself


def render(recs: list[dict]) -> str:
    lines = ["# Experimentbuch", "", "Erzeugt aus `research/experiments.json` (`python tools/experiment_ledger.py render`); nicht von Hand ändern. Status: " + ", ".join(STATUSES) + ". Zahlen, Quellen und Begründungen im Feld Ergebnis; Entscheidungen auch in `research/DECISIONS.md`.", "",
             "| ID | Status | Hypothese | Lauf | Ergebnis | Entscheidung |", "|---|---|---|---|---|---|"]
    for r in recs:
        res = "; ".join(x for x in (r.get("quality") and f"Qualität: {r['quality']}", r.get("performance") and f"Leistung: {r['performance']}", r.get("note")) if x)
        lines.append(f"| {r['id']} | {r['status']} | {r['hypothesis']} | {r.get('run_id') or '–'} | {res or '–'} | {r.get('decision') or '–'}{(': ' + r['reason']) if r.get('reason') else ''} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["check", "next", "render"])
    a = ap.parse_args(argv)
    recs = load()
    if a.cmd == "check":
        p = problems(recs)
        print("\n".join(p) if p else f"ok: {len(recs)} experiments")
        return 1 if p else 0
    if a.cmd == "next":
        for r in runnable(recs):
            print(f"{r['id']} (priority {r.get('priority', 9)}): {r['hypothesis']}\n    {dispatch_command(r)}")
        return 0
    VIEW.write_text(render(recs), encoding="utf-8")
    print(f"written {VIEW}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
