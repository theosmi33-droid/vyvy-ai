#!/usr/bin/env python3
"""Audit of the repository's OWN issues and pull requests (read only): every one gets a class, an owner, a priority, how to reproduce it, what accepts it, and an evidence status. It joins the sources that exist
(Research Controller alerts, Upstream Scout tickets with `research/upstream/tickets.json`, the Failure KB, the release gates) and starts no tracker of its own: the issue number IS the identifier.

A closed ticket is not a fixed defect. `evidence` says what is known:
  nachgewiesen   the ticket names a run or a test that shows the fix (upstream tickets with a result, KB class with a test)
  automatisch    closed by the watcher that opened it, because its check passed again (no human evidence needed, no more than the check)
  ungeprüft      closed without a named run or test: the fix is not shown by this ticket
  veraltet       belongs to a decision that was replaced (training of the earlier adapter line)
  offen          open and current
  informativ     a report, not a defect

    python tools/issue_audit.py [--out research/reports/ISSUE_AUDIT]      reads `gh issue list` and `gh pr list` (authorised access), writes .json and .md
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = [  # (class, title pattern, owner, priority, reproduction, acceptance)
    ("training_alert", r"^(?:Kaggle|Colab) training failed|^Colab assigned no GPU|^Workflow failed: Train", "Research Controller", "P3", "Lauf-Adresse im Ticket; Training der früheren Adapterlinie (Qwen2.5)", "Lauf grün oder Linie per Nutzerentscheid beendet"),
    ("adapter_rejected", r"^(?:Adapter|Remeasure) rejected", "Research Controller", "P3", "Lauf-Adresse im Ticket (Bench LoRA)", "Entscheidung des Tores nachvollziehbar oder Linie beendet"),
    ("loop_health", r"^Loop health:", "Research Controller", "P3", "tools/loop_health.py gegen data/loop_state.json", "Prüfung besteht wieder (Wächter schließt selbst)"),
    ("weekly_report", r"^Weekly report", "Research Controller", "P4", "keine", "keine (Bericht)"),
    ("process_alert", r"^Holdout rotation due|^Workflow failed: Data check", "Release Gates", "P3", "Hinweis des Wächters im Ticket", "Rotation entschieden oder Prüfung bestanden"),
    ("pipeline_defect", r"^Watch does not report", "Research Controller", "P2", "Wächter (watch.yml) gegen einen von der Pipeline selbst gestarteten Bench-LoRA-Lauf", "Der Wächter meldet auch Ablehnungen der selbst gestarteten Läufe"),
    ("upstream", r"^Upstream:", "Upstream Scout", "P2", "siehe research/upstream/tickets.json und die Fehlerklasse", "Betroffenheit belegt, Regressionstest oder Nicht-Betroffenheit mit Beleg"),
]
SECURITY = re.compile(r"(?i)overflow|security|cve|unauthenticated|injection")
PERF = re.compile(r"(?i)perf|cache|re-prefill|memory|speed|latency|pages in flight")


def classify(issue: dict, tickets: dict, kb_by_issue: dict) -> dict:
    title = issue["title"]
    cls, owner, prio, repro, accept = next(((c, o, p, r, a) for c, pat, o, p, r, a in RULES if re.search(pat, title)), ("unklassifiziert", "offen", "P3", "", ""))
    closed = issue["state"].upper().startswith("C")
    comments = issue.get("comments") or []
    n = len(comments) if isinstance(comments, list) else int(comments or 0)
    t = tickets.get(str(issue["number"]), {})
    if cls == "upstream":
        done = bool(t.get("result"))
        evidence = "nachgewiesen" if done else ("ungeprüft" if closed else "offen")
        prio = "P1" if SECURITY.search(title) else prio
    elif cls in ("training_alert", "adapter_rejected", "process_alert"):
        evidence = "veraltet" if not closed or cls != "process_alert" else "automatisch"
        if closed and cls == "training_alert":
            evidence = "ungeprüft"
    elif cls == "loop_health":
        evidence = "automatisch" if closed else "veraltet"
    elif cls == "pipeline_defect":
        evidence = "ungeprüft" if closed else "veraltet"
    elif cls == "weekly_report":
        evidence = "informativ"
    else:
        evidence = "ungeprüft" if closed else "offen"
    flags = [f for f, rx in (("sicherheit", SECURITY), ("leistung", PERF)) if rx.search(title)]
    return {"number": issue["number"], "title": title, "state": "geschlossen" if closed else "offen", "created": (issue.get("createdAt") or "")[:10], "closed": (issue.get("closedAt") or "")[:10], "comments": n,
            "class": cls, "owner": owner, "priority": prio, "reproduction": repro, "acceptance": accept, "evidence": evidence, "flags": flags, "kb_classes": kb_by_issue.get(str(issue["number"]), [])}


def stem(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\(run \d+\)|\bvyvy-[\w.-]+|\b20\d\d-W\d+|\b20\d\d-\d\d-\d\d(?:-c\d+)?|\d{6,}", "#", title)).strip().lower()


def audit(issues: list[dict], prs: list[dict], tickets: dict | None = None, kb_by_issue: dict | None = None) -> dict:
    rows = [classify(i, tickets or {}, kb_by_issue or {}) for i in sorted(issues, key=lambda x: x["number"])]
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[stem(r["title"])].append(r)
    for g in groups.values():
        first_open = next((x for x in g if x["state"] == "offen"), None)
        for x in g:
            x["duplicate_of"] = first_open["number"] if first_open and x is not first_open and len(g) > 1 and x["class"] not in ("upstream", "weekly_report") and x["state"] == "offen" else None
    by_class: dict[str, dict] = defaultdict(lambda: {"offen": 0, "geschlossen": 0})
    for r in rows:
        by_class[r["class"]][r["state"]] += 1
    prs_rows = [{"number": p["number"], "title": p["title"], "state": p["state"], "merged": bool(p.get("mergedAt")), "branch": p.get("headRefName", "")} for p in prs]
    return {"issues": rows, "pull_requests": prs_rows, "summary": {"issues": len(rows), "open": sum(r["state"] == "offen" for r in rows), "closed": sum(r["state"] == "geschlossen" for r in rows), "pull_requests": len(prs_rows),
                                                                  "open_duplicates": sum(1 for r in rows if r.get("duplicate_of")), "by_class": dict(by_class), "evidence": {k: sum(r["evidence"] == k for r in rows) for k in sorted({r["evidence"] for r in rows})},
                                                                  "closed_without_evidence": [r["number"] for r in rows if r["state"] == "geschlossen" and r["evidence"] == "ungeprüft"],
                                                                  "security": [r["number"] for r in rows if "sicherheit" in r["flags"]], "performance": [r["number"] for r in rows if "leistung" in r["flags"]]}}


def markdown(rep: dict) -> str:
    s = rep["summary"]
    out = ["# Audit der eigenen Issues und Pull Requests", "", f"{s['issues']} Issues ({s['open']} offen, {s['closed']} geschlossen), {s['pull_requests']} Pull Requests. Ein geschlossenes Ticket gilt nicht als behobener Fehler; die Spalte Nachweis sagt, was bekannt ist.", "",
           f"Nachweis: {s['evidence']}. Offene Dubletten: {s['open_duplicates']}. Geschlossen ohne Nachweis: {s['closed_without_evidence'] or 'keine'}. Sicherheit: {s['security']}. Leistung: {s['performance']}.", "",
           "| # | Zustand | Klasse | Priorität | Zuständig | Nachweis | Dublette von | Titel |", "|---|---|---|---|---|---|---|---|"]
    for r in rep["issues"]:
        out.append(f"| {r['number']} | {r['state']} | {r['class']} | {r['priority']} | {r['owner']} | {r['evidence']} | {r['duplicate_of'] or '-'} | {r['title'][:80]} |")
    return "\n".join(out) + "\n"


def gh_json(*args: str) -> list:
    return json.loads(subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", default=str(ROOT / "research" / "reports" / "ISSUE_AUDIT"))
    a = p.parse_args(argv)
    issues = gh_json("issue", "list", "--state", "all", "--limit", "500", "--json", "number,title,state,createdAt,closedAt,comments")
    prs = gh_json("pr", "list", "--state", "all", "--limit", "500", "--json", "number,title,state,mergedAt,headRefName")
    tp = ROOT / "research" / "upstream" / "tickets.json"
    tickets = {}
    if tp.exists():
        for t in json.loads(tp.read_text(encoding="utf-8")).values():
            if isinstance(t, dict) and t.get("issue"):
                tickets[str(t["issue"])] = t
    rep = audit(issues, prs, tickets)
    Path(a.out + ".json").write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    Path(a.out + ".md").write_text(markdown(rep), encoding="utf-8")
    print(json.dumps(rep["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
