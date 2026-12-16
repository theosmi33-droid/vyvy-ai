#!/usr/bin/env python3
"""Regression matrix before a change counts as landed (P1-007). Two parts, and the second is the one that was missing:

  1. the deterministic matrix: the engine's behaviour per dimension (date understanding, conversation corrections, compound requests, document references, tool selection, tenant separation, purpose
     check, completeness), run locally with the narrowest tests that cover it (no whole suite), the result one line per dimension;
  2. the evidence the matrix cannot give: a change on the PATH OF EVERY REQUEST (router, tools, state, guard, semantics, scope check, route schema, runtime client, authorisation, data layer) needs a run
     with the REAL model on both hardware classes (suites human and isolation) whose commit contains that change. Until such a run is done, the change is `not confirmed`, whatever the unit tests say
     (lesson of 08.12.2026: an engine change that every ideal-route test passed cost 14 cases in the real run).

    python tools/regression_matrix.py run [--only dimension]          the deterministic matrix; exit 1 at the first failing dimension's end
    python tools/regression_matrix.py evidence [--base REF]           which real-model runs the changes since REF need, and which of them exist (reads research/office_queue*.json)
    python tools/regression_matrix.py gate [--base REF]               exit 1 while a needed real-model run is missing
External data that was consumed (A-I) is regression data only: it is part of `Vollständigkeit` (tests/test_external_cases.py, tests/test_reality_lab.py); it is never an independent statement (tools/protect_guard.py).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MATRIX = {
    "Datumsverständnis": ["tests/test_vyvy_dates.py", "tests/test_vyvy_dach.py", "tests/test_vyvy_periods.py", "tests/test_vyvy_task_dates.py"],
    "Gesprächskorrekturen": ["tests/test_vyvy_dialogs.py", "tests/test_vyvy_scope_followup.py", "tests/test_vyvy_lab_fixes.py", "tests/test_vyvy_alltag_regressions.py"],
    "Zusammengesetzte Anfragen": ["tests/test_vyvy_parts.py", "tests/test_vyvy_engine_rc3.py"],
    "Dokumentbezüge": ["tests/test_vyvy_attachments.py", "tests/test_vyvy_doc_compare.py", "tests/test_vyvy_sheets.py", "tests/test_vyvy_inputs.py", "tests/test_mailtrim.py"],
    "Werkzeugwahl": ["tests/test_vyvy_cases.py", "tests/test_vyvy_cases_human.py", "tests/test_vyvy_tool_reliability.py", "tests/test_model_pack.py"],
    "Mandantentrennung": ["tests/test_vyvy_isolation.py", "tests/test_vyvy_core.py", "tests/test_vyvy_partner_data_http.py", "tests/test_host_contract.py", "tests/test_cache_contamination.py"],
    "Zweckprüfung": ["tests/test_vyvy_ai_act.py", "tests/test_vyvy_rag_security.py"],
    "Vollständigkeit": ["tests/test_reality_lab.py", "tests/test_external_cases.py", "tests/test_external_fixture_robustness.py", "tests/test_vyvy_checklist.py", "tests/test_export_training.py", "tests/test_model_watch.py", "tests/test_vyvy_failure_classes.py", "tests/test_vyvy_upstream_classes.py", "tests/test_sovereignty.py", "tests/test_model_battery.py", "tests/test_model_registry.py", "tests/test_model_update.py", "tests/test_challenger_filter.py", "tests/test_champion_challenger.py"],
}
REQUEST_PATH = ("vyvy_core/router.py", "vyvy_core/tools.py", "vyvy_core/state.py", "vyvy_core/guard.py", "vyvy_core/semantics.py", "vyvy_core/ai_act.py", "vyvy_core/route_schema.py", "vyvy_core/llm.py",
                "vyvy_core/auth.py", "vyvy_core/data.py", "vyvy_core/partner_data_http.py", "vyvy_core/verify.py")
CLASSES = {"Professional (Q6_K)": "Q6_K", "Edge (Q4_K_M)": "Q4_K_M"}
SUITES = ("human", "isolation")


def run_matrix(only: str | None = None, runner=None) -> dict:
    runner = runner or (lambda files: subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files], cwd=ROOT, capture_output=True, text=True))
    out = {}
    for dim, files in MATRIX.items():
        if only and dim != only:
            continue
        p = runner([f for f in files if (ROOT / f).exists()])
        tail = (p.stdout or "").strip().splitlines()[-1:] or [""]
        m = re.search(r"(\d+) passed", tail[0])
        f = re.search(r"(\d+) failed", tail[0])
        out[dim] = {"ok": p.returncode == 0, "passed": int(m.group(1)) if m else 0, "failed": int(f.group(1)) if f else 0, "files": len(files)}
    return out


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def last_request_path_change(base: str) -> tuple[str, list[str]]:
    """(the newest commit since BASE that touched the path of every request, the files it touched there); ('', []) when there is none."""
    commits = git("log", "--format=%H", f"{base}..HEAD", "--", *REQUEST_PATH).split()
    if not commits:
        return "", []
    files = [f for f in git("diff-tree", "--no-commit-id", "--name-only", "-r", commits[0]).split() if f in REQUEST_PATH]
    return commits[0], files


def covers(change: str, run_commit: str) -> bool:
    """The run used a commit that contains the change."""
    return bool(change and run_commit) and subprocess.run(["git", "merge-base", "--is-ancestor", change, run_commit], cwd=ROOT).returncode == 0


def evidence(queue: dict, state: dict, change: str, covers=covers) -> list[dict]:
    """Per hardware class and suite: is there a finished run of the real model on a commit that contains the change?"""
    need = []
    for cls, mark in CLASSES.items():
        for suite in SUITES:
            runs = []
            for e in queue.get("entries", []):
                inp = e.get("inputs", {})
                s = state.get("entries", {}).get(e["id"], {})
                if e.get("workflow") == "quant-office.yml" and inp.get("cases_suite") == suite and mark in inp.get("files", "") and not inp.get("ab") and not inp.get("shard") and s.get("status") == "done":
                    runs.append((e["id"], s.get("run_id"), s.get("run_commit", "")))
            ok = [r for r in runs if covers(change, r[2])]
            need.append({"class": cls, "suite": suite, "present": bool(ok), "run": ok[0][1] if ok else None, "entry": ok[0][0] if ok else None})
    return need


def public_run(runner=None) -> dict | None:
    """The last finished public test run (tests.yml) on main, read with gh; None when gh or the network is not there (then nothing is claimed). A red run must not stay
    unnoticed over further landings (16.12.2026: red from b3996bb5 to 828772f0 over many landings): it is a FAIL until a landing names it as the one it repairs."""
    import shutil
    import subprocess

    if runner is None:
        if not shutil.which("gh"):
            return None
        def runner(cmd):
            return subprocess.run(cmd, capture_output=True, text=True, timeout=30, cwd=ROOT).stdout
    try:
        out = runner(["gh", "run", "list", "--workflow", "tests.yml", "--branch", "main", "--limit", "15", "--json", "databaseId,headSha,conclusion,status"])
        runs = json.loads(out or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    fertig = [r for r in runs if r.get("status", "completed") == "completed"]
    entschieden = [r for r in fertig if r.get("conclusion") not in ("cancelled", "skipped", "stale")]  # a run cancelled because a newer push replaced it decided nothing
    if not entschieden:
        return None
    lauf = dict(entschieden[0])
    lauf["ungeprueft"] = runs.index(entschieden[0])  # landings after it without a decided run of their own (cancelled or still running)
    return lauf


def public_run_line(run: dict | None, repaired: str = "") -> tuple[bool, str]:
    if run is None:
        return True, "ok   Öffentlicher Testlauf            nicht lesbar (kein gh oder kein Netz), nichts behauptet"
    if run.get("conclusion") in ("success", "skipped") and run.get("ungeprueft", 0) >= 1:  # every landing needs its own decided run, already the first without one is unproven (auditor 16.12.2026)
        return False, f"FAIL Öffentlicher Testlauf            zuletzt grün auf {str(run.get('headSha'))[:8]}, danach {run['ungeprueft']} Landung(en) ohne entschiedenen Lauf: erst das Ergebnis abwarten"
    if run.get("conclusion") in ("success", "skipped"):
        return True, f"ok   Öffentlicher Testlauf            grün auf {str(run.get('headSha'))[:8]}" + (f" ({run['ungeprueft']} Landung(en) danach noch ohne Ergebnis)" if run.get("ungeprueft") else "")
    if repaired and repaired == str(run.get("databaseId")):
        return True, f"ok   Öffentlicher Testlauf            rot auf {str(run.get('headSha'))[:8]} (Lauf {run.get('databaseId')}), diese Landung repariert ihn"
    return False, f"FAIL Öffentlicher Testlauf            {run.get('conclusion')} auf {str(run.get('headSha'))[:8]} (Lauf {run.get('databaseId')}): erst beheben; eine Reparatur nennt ihn mit VYVY_REPARIERT_LAUF={run.get('databaseId')}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--only")
    for name in ("evidence", "gate"):
        e = sub.add_parser(name)
        e.add_argument("--base", default="origin/main~30")
    a = p.parse_args(argv)
    if a.cmd == "run":
        res = run_matrix(a.only)
        for dim, v in res.items():
            print(f"{'ok  ' if v['ok'] else 'FAIL'} {dim:28} {v['passed']} bestanden, {v['failed']} rot")
        ok_public, line = public_run_line(public_run(), os.environ.get("VYVY_REPARIERT_LAUF", ""))
        print(line)
        return 0 if all(v["ok"] for v in res.values()) and ok_public else 1
    change, files = last_request_path_change(a.base)
    if not change:
        print("Keine Änderung am Weg jeder Anfrage seit", a.base, "- kein Echtlauf nötig.")
        return 0
    q = json.loads((ROOT / "research" / "office_queue.json").read_text(encoding="utf-8"))
    s = json.loads((ROOT / "research" / "office_queue_state.json").read_text(encoding="utf-8"))
    need = evidence(q, s, change)
    print(f"Letzte Änderung am Anfrageweg: {change[:10]} ({', '.join(files)})")
    for n in need:
        print(f"{'BELEGT' if n['present'] else 'OFFEN '} {n['class']:20} {n['suite']:10}" + (f" Lauf {n['run']} ({n['entry']})" if n["present"] else ": kein beendeter Echtlauf auf einem Stand mit dieser Änderung"))
    open_ = [n for n in need if not n["present"]]
    print(f"\n{'Nicht bestätigt: ' + str(len(open_)) + ' Echtläufe fehlen.' if open_ else 'Bestätigt durch Echtläufe auf beiden Klassen.'}")
    return 1 if (a.cmd == "gate" and open_) else 0


if __name__ == "__main__":
    sys.exit(main())
