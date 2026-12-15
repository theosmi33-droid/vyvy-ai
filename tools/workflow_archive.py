#!/usr/bin/env python3
"""Reversible archiving of historical workflows into research/archive/workflows (owner decision 15.12.2026: small, traceable packages, nothing deleted, no security check weakened).

    python tools/workflow_archive.py check  --package N a.yml b.yml      dependency check, read only (repository references, queues, callers, protected list, exceptions, runs active now)
    python tools/workflow_archive.py move   --package N a.yml b.yml      check, then `git mv`, update docs/REPO_MAP.md and research/archive/workflows/ARCHIVE_INDEX.json
    python tools/workflow_archive.py restore a.yml                        the way back: `git mv` to .github/workflows, REPO_MAP entry, index entry removed

A workflow is refused (exit 2) when: it is on the protected list or among the owner's exceptions (kaggle, colab, model store, arm profile), a test reads its file or names it as a path (unless the package declares
the adapted tests with --adapted-tests), another workflow calls it, a queue names it, a run is active now, or it is not part of the inventory. The index keeps for each file the date, package, original state and reason
and the way back. Historical results, tests and the file itself stay in the repository.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import workflow_inventory as W  # noqa: E402

ARCHIVE = ROOT / "research" / "archive" / "workflows"
INDEX = ARCHIVE / "ARCHIVE_INDEX.json"
OWNER_EXCEPTIONS = {"kaggle-status.yml", "kaggle-diag.yml", "kaggle-kernel-log.yml", "model-store.yml", "colab-probe.yml", "arm-profile.yml"}


def load_index() -> dict:
    return json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.is_file() else {"schema": 1, "note": "Archivierte Arbeitsabläufe (reversibel): `python tools/workflow_archive.py restore <datei>` stellt sie wieder her.", "entries": []}


def problems(files: list[str], inv: dict, adapted_tests: set[str], github: bool = True) -> dict[str, list[str]]:
    by = {e["file"]: e for e in inv["entries"]}
    out: dict[str, list[str]] = {}
    gh = W.github_facts(files) if github else {"workflows": {}}
    for f in files:
        p: list[str] = []
        e = by.get(f)
        if f in OWNER_EXCEPTIONS:
            p.append("Ausnahme des Eigentümers")
        if f in W.PROTECTED:
            p.append("geschützt: " + W.PROTECTED[f])
        word = next((w for w in W.PRODUCT_WORDS if w in f), None)
        if word:
            p.append(f"Name nennt Sicherheit, Test, Qualifikation oder Freigabe ({word})")
        if e is None:
            p.append("nicht im Bestand (.github/workflows)")
        else:
            if e["recommendation"] == "keep":
                p.append("die Bestandsaufnahme empfiehlt Behalten: " + e["reason"][:80])
            tests = [t for t in e["references"].get("tests", []) if t not in adapted_tests]
            if tests:
                p.append("Tests nennen die Datei: " + ", ".join(tests))
            if e["called_by"]:
                p.append("wird aufgerufen von " + ", ".join(e["called_by"]))
            if e["used_by_queue"]:
                p.append("steht in " + ", ".join(e["used_by_queue"]))
            t = e["triggers"]
            if t["schedule"] or t["push_or_pull_request"] or t["workflow_call"] or t["workflow_run"]:
                p.append("automatischer Auslöser")
        if (gh["workflows"].get(f) or {}).get("active_now"):
            p.append("ein Lauf ist aktiv")
        out[f] = p
    return out


def remove_from_map(files: list[str]) -> None:
    m = ROOT / "docs" / "REPO_MAP.md"
    t = m.read_text(encoding="utf-8")
    for f in files:
        tok = f"`{f}`"
        if f"{tok} · " in t:
            t = t.replace(f"{tok} · ", "", 1)
        elif f" · {tok}" in t:
            t = t.replace(f" · {tok}", "", 1)
        else:
            raise SystemExit(f"{f} steht nicht in docs/REPO_MAP.md")
    m.write_text(t, encoding="utf-8")


def add_to_map_section(files: list[str], package: int) -> None:
    m = ROOT / "docs" / "REPO_MAP.md"
    t = m.read_text(encoding="utf-8")
    head = "## Archivierte Arbeitsabläufe (`research/archive/workflows/`)"
    if head not in t:
        t = t.rstrip("\n") + f"\n\n{head}\n\nReversibel verschoben (Eigentümerentscheid 15.12.2026), Einzelheiten und Rückweg je Datei in `research/archive/workflows/ARCHIVE_INDEX.json`; Wiederherstellung mit `python tools/workflow_archive.py restore <datei>`. Die Dateien selbst stehen im Archivordner.\n"
    t = t.rstrip("\n") + f"\n\nPaket {package}: " + ", ".join(f.replace(".yml", "") for f in files) + "\n"
    m.write_text(t, encoding="utf-8")


def git(*args: str) -> None:
    subprocess.run(["git", *args], cwd=ROOT, check=True)


def cmd_check(files, package, adapted, github=True) -> int:
    inv = json.loads((ROOT / "research" / "workflow_inventory.json").read_text(encoding="utf-8"))
    res = problems(files, inv, adapted, github)
    bad = {f: p for f, p in res.items() if p}
    for f in files:
        print(("REFUSED " if f in bad else "ok      ") + f + ("  " + "; ".join(bad[f]) if f in bad else ""))
    return 2 if bad else 0


def cmd_move(files, package, adapted) -> int:
    if cmd_check(files, package, adapted) != 0:
        return 2
    inv = json.loads((ROOT / "research" / "workflow_inventory.json").read_text(encoding="utf-8"))
    by = {e["file"]: e for e in inv["entries"]}
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    idx = load_index()
    for f in files:
        git("mv", f".github/workflows/{f}", f"research/archive/workflows/{f}")
        e = by[f]
        idx["entries"].append({"file": f, "archived_on": time.strftime("%Y-%m-%d"), "package": package, "original_state": e["repo_map_state"], "purpose": e["purpose"][:200], "reason": e["reason"], "last_run": (e["github"].get("last_run") or "nie")[:10],
                               "way_back": f"python tools/workflow_archive.py restore {f}"})
    INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    remove_from_map(files)
    add_to_map_section(files, package)
    print(f"{len(files)} Arbeitsabläufe archiviert (Paket {package})")
    return 0


def cmd_restore(files) -> int:
    idx = load_index()
    for f in files:
        if not any(e["file"] == f for e in idx["entries"]):
            print("nicht im Archivindex:", f)
            return 2
        git("mv", f"research/archive/workflows/{f}", f".github/workflows/{f}")
        idx["entries"] = [e for e in idx["entries"] if e["file"] != f]
        m = ROOT / "docs" / "REPO_MAP.md"
        t = m.read_text(encoding="utf-8")
        t = t.replace("### Altbestand\n", f"### Altbestand\n`{f}` · ", 1) if "### Altbestand\n" in t else t
        m.write_text(t, encoding="utf-8")
    INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wiederhergestellt:", ", ".join(files))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("check", "move"):
        s = sub.add_parser(n)
        s.add_argument("--package", type=int, required=True)
        s.add_argument("--adapted-tests", default="", help="test files that were adapted to the new path, comma separated")
        s.add_argument("--no-github", action="store_true")
        s.add_argument("files", nargs="+")
    r = sub.add_parser("restore")
    r.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "restore":
        return cmd_restore(a.files)
    adapted = {x for x in a.adapted_tests.split(",") if x}
    if a.cmd == "check":
        return cmd_check(a.files, a.package, adapted, not a.no_github)
    return cmd_move(a.files, a.package, adapted)


if __name__ == "__main__":
    sys.exit(main())
