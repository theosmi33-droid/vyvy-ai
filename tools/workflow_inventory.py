#!/usr/bin/env python3
"""Machine-readable inventory of every workflow with a recommendation (keep, merge, disable, archive) and the evidence for it. Read only: it moves nothing and switches nothing off.

    python tools/workflow_inventory.py build --out research/workflow_inventory.json [--no-github]
    python tools/workflow_inventory.py list [--recommendation archive]
    python tools/workflow_inventory.py decisions --out research/WORKFLOW_DECISIONS.md

Per workflow: the purpose (first comment lines or the name), the state of docs/REPO_MAP.md (aktuell, Messlauf, Forschung, Altbestand), the triggers (dispatch, schedule, push and pull request, workflow_call,
workflow_run), who starts it (other workflows by `uses:` or `workflow_run`, dispatches by `gh workflow run`, the queue files), references in tests, tools, core data and documentation, the artifacts it
produces and consumes, the secrets and external services it touches, the last run and runs that are active now (GitHub, read only), and whether a required status check of the branch protection names it.
The recommendation follows fixed rules (see `recommend`); every one names its reason and the way back. `keep` is the default for everything the evidence does not clearly retire.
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
WF = ROOT / ".github" / "workflows"
SEARCH_DIRS = ("tests", "tools", "vyvy_core", "core", "docs", "research", "data", "README.md", ".github/actions")
PRODUCT_WORDS = ("security", "safety", "qualify", "accept", "protected", "release", "readiness", "fault", "tests", "heartbeat", "main-red", "guard", "invariant", "sbom", "licen")
STATES = ("aktuell", "Messlauf", "Forschung", "Altbestand")
EXTERNAL = {"kaggle": r"kaggle", "colab": r"colab", "huggingface": r"huggingface|hf_fetch|HF_TOKEN", "claude": r"ANTHROPIC|anthropic"}


def gh_json(*args: str):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def repo_map_states() -> dict[str, str]:
    out, cur = {}, None
    for ln in (ROOT / "docs" / "REPO_MAP.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^###\s+(\S+)", ln)
        if m:
            cur = m.group(1) if m.group(1) in STATES else None
        elif cur:
            for f in re.findall(r"`([\w.-]+\.yml)`", ln):
                out[f] = cur
    return out


def triggers(text: str) -> dict:
    return {"workflow_dispatch": bool(re.search(r"(?m)^\s{2}workflow_dispatch:", text)), "schedule": re.findall(r"cron:\s*['\"]([^'\"]+)['\"]", text), "push_or_pull_request": bool(re.search(r"(?m)^\s{2}(push|pull_request):", text)),
            "workflow_call": bool(re.search(r"(?m)^\s{2}workflow_call:", text)), "workflow_run": re.findall(r"(?s)workflow_run:\s*\n\s*workflows:\s*\[([^\]]*)\]", text)}


def purpose(text: str, name: str) -> str:
    comment = [ln.lstrip("# ").strip() for ln in text.splitlines()[:12] if ln.startswith("#")]
    return (" ".join(comment[:2]) or name)[:260]


def artifacts(text: str) -> dict:
    produced = re.findall(r"(?s)upload-artifact@[^\n]*\n(?:[^\n]*\n){0,6}?\s+name:\s*([^\n]+)", text)
    consumed = re.findall(r"run download[^\n]*?-n\s+([\w-]+)", text) + re.findall(r"download-artifact@[^\n]*\n(?:[^\n]*\n){0,4}?\s+name:\s*([^\n]+)", text)
    return {"produced": sorted({p.strip().strip("'\"") for p in produced}), "consumed": sorted({c.strip().strip("'\"") for c in consumed})}


def reference_index(files: list[str]) -> dict[str, dict[str, list[str]]]:
    """Which repository files mention which workflow file name (one pass over the text of tests, tools, core data and documentation)."""
    res: dict[str, dict[str, list[str]]] = {f: defaultdict(list) for f in files}
    pat = re.compile(r"[\w-]+\.yml")
    names = set(files)
    for d in SEARCH_DIRS:
        base = ROOT / d
        paths = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file() and p.suffix in (".py", ".json", ".md", ".yml", ".txt", ".sh") and "archive" not in p.parts)
        for p in paths:
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in set(pat.findall(text)) & names:
                kind = "tests" if p.parts[len(ROOT.parts)] == "tests" else "tools" if p.parts[len(ROOT.parts)] in ("tools", "vyvy_core") else "data" if p.parts[len(ROOT.parts)] in ("core", "data") else "docs"
                res[m][kind].append(str(p.relative_to(ROOT)))
    return res


def callers(files: list[str], texts: dict[str, str], names: dict[str, str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {f: [] for f in files}
    for f, t in texts.items():
        for g in files:
            if g != f and re.search(r"uses:\s*\./\.github/workflows/" + re.escape(g), t):
                out[g].append(f"{f} (workflow_call)")
            if g != f and re.search(r"(gh workflow run|dispatch)\s+['\"]?" + re.escape(g), t):
                out[g].append(f"{f} (Dispatch)")
        for ref in re.findall(r"workflow_run:\s*\n\s*workflows:\s*\[([^\]]*)\]", t):
            for nm in re.findall(r"['\"]?([^,'\"\]]+)['\"]?", ref):
                for g, gname in names.items():
                    if gname.strip() == nm.strip() and g != f:
                        out[g].append(f"{f} (workflow_run)")
    return out


def queue_users() -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    for q, key in (("research/office_queue.json", "workflow"), ("research/queue.json", "workflow")):
        try:
            d = json.loads((ROOT / q).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for e in d.get("entries") or d.get("tasks") or []:
            if e.get(key):
                out[e[key]].append(q)
    return out


def github_facts(files: list[str]) -> dict:
    facts: dict = {"available": False, "workflows": {}, "branch_protection": None}
    wfs = gh_json("api", "repos/theosmi33-droid/vyvy-ai/actions/workflows?per_page=200")
    if not wfs:
        return facts
    facts["available"] = True
    by_path = {w["path"].split("/")[-1]: w for w in wfs["workflows"]}
    for f in files:
        w = by_path.get(f)
        if not w:
            continue
        runs = gh_json("api", f"repos/theosmi33-droid/vyvy-ai/actions/workflows/{w['id']}/runs?per_page=1") or {}
        last = (runs.get("workflow_runs") or [None])[0]
        active = gh_json("api", f"repos/theosmi33-droid/vyvy-ai/actions/workflows/{w['id']}/runs?status=in_progress&per_page=5") or {}
        queued = gh_json("api", f"repos/theosmi33-droid/vyvy-ai/actions/workflows/{w['id']}/runs?status=queued&per_page=5") or {}
        facts["workflows"][f] = {"state": w["state"], "total_runs": runs.get("total_count"), "last_run": (last or {}).get("created_at"), "last_conclusion": (last or {}).get("conclusion"),
                                 "active_now": (active.get("total_count") or 0) + (queued.get("total_count") or 0)}
    prot = gh_json("api", "repos/theosmi33-droid/vyvy-ai/branches/main/protection")
    rules = gh_json("api", "repos/theosmi33-droid/vyvy-ai/rulesets")
    facts["branch_protection"] = {"classic": prot, "rulesets": rules}
    return facts


def required_checks(facts: dict) -> set[str]:
    out: set[str] = set()
    prot = (facts.get("branch_protection") or {}).get("classic") or {}
    for c in (prot.get("required_status_checks") or {}).get("contexts") or []:
        out.add(c)
    return out


def recommend(e: dict) -> tuple[str, str, str]:
    """(recommendation, reason, way back). Fixed rules, strictest first; anything unclear stays `keep`."""
    f, state = e["file"], e["repo_map_state"]
    refs = e["references"]
    why_keep = []
    if state == "aktuell":
        why_keep.append("laut Repository-Karte aktuell")
    if any(w in f for w in PRODUCT_WORDS):
        why_keep.append("Name nennt Sicherheit, Test, Qualifikation oder Freigabe")
    if e["triggers"]["schedule"] or e["triggers"]["push_or_pull_request"] or e["triggers"]["workflow_call"] or e["triggers"]["workflow_run"]:
        why_keep.append("läuft automatisch (Zeitplan, Push, Aufruf oder Folgelauf)")
    if e["called_by"]:
        why_keep.append("wird von anderen Abläufen aufgerufen")
    if e["used_by_queue"]:
        why_keep.append("steht in einer Warteschlange")
    if e["required_status_check"]:
        why_keep.append("verlangte Statusprüfung")
    if e["github"].get("active_now"):
        why_keep.append("läuft gerade")
    if refs.get("tests"):
        why_keep.append("wird von Tests genannt")
    if why_keep:
        return "keep", "; ".join(why_keep), "-"
    consumers = e["artifacts"]["produced"]
    if state in ("Altbestand", "Forschung") or not state:
        n_runs = e["github"].get("total_runs")
        last = e["github"].get("last_run") or "nie"
        if state == "Altbestand":
            return "archive", f"Altbestand ohne Aufrufer, Auslöser oder Testbezug; letzter Lauf {last}", "git mv zurück nach .github/workflows und `gh workflow enable`"
        return "disable", f"Forschung ohne Aufrufer oder Testbezug (letzter Lauf {last}, Läufe gesamt {n_runs}); erst deaktivieren, nach Ablauf der Probezeit archivieren", "`gh workflow enable`"
    if state == "Messlauf":
        return "keep", "Messlauf der Produktlinie (Nachweis in Experimentbuch oder Entscheidungen)", "-"
    return "keep", "keine Evidenz zum Ausmustern", "-"


def build(use_github: bool = True) -> dict:
    files = sorted(p.name for p in WF.glob("*.yml"))
    texts = {f: (WF / f).read_text(encoding="utf-8") for f in files}
    names = {f: (re.search(r"(?m)^name:\s*(.+)$", t) or [None, f])[1].strip().strip("'\"") for f, t in texts.items()}
    states = repo_map_states()
    refs = reference_index(files)
    called = callers(files, texts, names)
    queue = queue_users()
    gh = github_facts(files) if use_github else {"available": False, "workflows": {}, "branch_protection": None}
    required = required_checks(gh)
    entries = []
    for f in files:
        t = texts[f]
        e = {"file": f, "name": names[f], "purpose": purpose(t, names[f]), "repo_map_state": states.get(f, ""), "triggers": triggers(t), "called_by": sorted(set(called[f])), "used_by_queue": queue.get(f, []),
             "references": {k: sorted(set(v)) for k, v in refs[f].items()}, "artifacts": artifacts(t), "secrets": sorted(set(re.findall(r"secrets\.([A-Z0-9_]+)", t)) - {"GITHUB_TOKEN"}),
             "external": sorted(k for k, pat in EXTERNAL.items() if re.search(pat, t, re.I)), "github": gh["workflows"].get(f, {}), "required_status_check": names[f] in required or f in required}
        e["recommendation"], e["reason"], e["way_back"] = recommend(e)
        entries.append(e)
    prot = gh.get("branch_protection") or {}
    return {"schema": 1, "github_read": gh["available"], "count": len(entries), "branch_protection": {"classic_required_checks": sorted(required), "rulesets": [r.get("name") for r in (prot.get("rulesets") or [])] if isinstance(prot.get("rulesets"), list) else None,
            "note": "gelesen mit dem Konto des Eigentümers; fehlt der Eintrag, war die Schnittstelle nicht lesbar oder es gibt keinen Schutz"}, "entries": entries}


def decisions_md(inv: dict) -> str:
    by = defaultdict(list)
    for e in inv["entries"]:
        by[e["recommendation"]].append(e)
    out = ["# Entscheidungsliste der Workflows (erzeugt aus `research/workflow_inventory.json`, nichts bewegt)", "", f"{inv['count']} Workflows. Keep: {len(by['keep'])}, deaktivieren: {len(by['disable'])}, archivieren: {len(by['archive'])}, zusammenführen: {len(by['merge'])}.", ""]
    for rec in ("archive", "disable", "merge"):
        if by[rec]:
            out += [f"## {rec}", "", "| Workflow | Zweck | Letzter Lauf | Begründung | Rückweg |", "|---|---|---|---|---|"]
            for e in by[rec]:
                out.append(f"| `{e['file']}` | {e['purpose'][:90].replace('|', '/')} | {(e['github'].get('last_run') or 'nie')[:10]} | {e['reason'].replace('|', '/')} | {e['way_back']} |")
            out.append("")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", type=Path, default=ROOT / "research" / "workflow_inventory.json")
    b.add_argument("--no-github", action="store_true")
    ls = sub.add_parser("list")
    ls.add_argument("--recommendation", default=None)
    d = sub.add_parser("decisions")
    d.add_argument("--out", type=Path, default=ROOT / "research" / "WORKFLOW_DECISIONS.md")
    a = ap.parse_args(argv)
    path = ROOT / "research" / "workflow_inventory.json"
    if a.cmd == "build":
        inv = build(not a.no_github)
        a.out.write_text(json.dumps(inv, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        c = defaultdict(int)
        for e in inv["entries"]:
            c[e["recommendation"]] += 1
        print(json.dumps(dict(c)), "github gelesen:", inv["github_read"])
        return 0
    inv = json.loads(path.read_text(encoding="utf-8"))
    if a.cmd == "list":
        for e in inv["entries"]:
            if not a.recommendation or e["recommendation"] == a.recommendation:
                print(f"{e['recommendation']:8s} {e['file']:42s} {e['reason'][:90]}")
        return 0
    a.out.write_text(decisions_md(inv), encoding="utf-8")
    print("geschrieben:", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
