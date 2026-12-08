#!/usr/bin/env python3
"""Security check of the library versions that are ACTUALLY used (P1-006), against the open vulnerability database OSV (https://osv.dev, the data behind osv-scanner; official interface, no key).

What counts as used: the pinned requirements files, the `pip install name==version` lines of the workflows (the environments that run the product's tests and measurements), and the pinned commits of
the inference runtime that the workflows build. A requirement without a version is reported as `unpinned` (no statement possible), never guessed. The result lists, per item, the advisories OSV knows
for exactly that version or commit; a finding names the Failure-KB class it belongs to when one matches (by project) and is a ticket for an executable regression test or an upgrade, not a verdict.

    python tools/dependency_audit.py [--out research/reports/DEPENDENCY_AUDIT]      queries OSV (network); exit 0 whatever the findings (a report, not a gate)
    python tools/dependency_audit.py --inventory                                     only the inventory, no network
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OSV = "https://api.osv.dev/v1/querybatch"
REQ_FILES = ["requirements.txt", "research/requirements-runtime-next.txt", "tools/semantic-requirements.txt", "tools/semantic-kernel-requirements.txt"]
PIN = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*==\s*([A-Za-z0-9_.!+*-]+)")
INLINE = re.compile(r"pip install[^\n#|]*")
FORK_REPO = {"PrismML-Eng/llama.cpp": "https://github.com/PrismML-Eng/llama.cpp", "ggml-org/llama.cpp": "https://github.com/ggml-org/llama.cpp"}
SHA = re.compile(r"\b[0-9a-f]{40}\b")


def inventory(root: Path = ROOT) -> list[dict]:
    items: dict[tuple, dict] = {}

    def add(kind, name, version, where):
        key = (kind, name.lower(), version)
        items.setdefault(key, {"kind": kind, "name": name, "version": version, "where": []})["where"].append(where)

    for rel in REQ_FILES:
        f = root / rel
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                line = line.split("#")[0].strip()
                if not line or line.startswith(("-", "http")):
                    continue
                m = PIN.match(line)
                add("pypi", m.group(1) if m else re.split(r"[<>=!~\[ ]", line)[0], m.group(2) if m else None, rel)
    for wf in sorted((root / ".github" / "workflows").glob("*.yml")) if (root / ".github" / "workflows").exists() else []:
        text = wf.read_text(encoding="utf-8")
        for m in INLINE.finditer(text):
            for tok in m.group(0).split():
                if "==" in tok and not tok.startswith(("-", "http")):
                    p = PIN.match(tok.strip("\"'"))
                    if p and "*" not in p.group(2):
                        add("pypi", p.group(1), p.group(2), f".github/workflows/{wf.name}")
        if "fork_commit" in text or "llama.cpp" in text:
            repo = "PrismML-Eng/llama.cpp" if "PrismML-Eng/llama.cpp" in text else "ggml-org/llama.cpp"
            for sha in set(SHA.findall(re.sub(r"uses:\s*\S+@[0-9a-f]{40}", "", text))):
                if re.search(rf'default:\s*"{sha}"', text):
                    add("git", repo, sha, f".github/workflows/{wf.name}")
    return sorted(items.values(), key=lambda i: (i["kind"], i["name"].lower(), str(i["version"])))


def query_body(items: list[dict]) -> dict:
    qs = []
    for i in items:
        if i["kind"] == "pypi" and i["version"]:
            qs.append({"package": {"name": i["name"], "ecosystem": "PyPI"}, "version": i["version"]})
        elif i["kind"] == "git":
            qs.append({"commit": i["version"]})
        else:
            qs.append({"package": {"name": i["name"], "ecosystem": "PyPI"}})  # unpinned: answered below as not decidable
    return {"queries": qs}


def post_osv(body: dict) -> dict:
    req = urllib.request.Request(OSV, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def audit(items: list[dict], fetch=post_osv, kb: dict | None = None) -> dict:
    """The report: per item the advisories OSV knows for exactly that version or commit. An item without a pinned version is `unpinned`: nothing is asserted for it."""
    answer = fetch(query_body(items)).get("results", [])
    classes = {}
    for c in (kb or {}).get("classes", []):
        for s in c.get("sources", []):
            classes.setdefault(s.get("project", "").lower(), []).append(c.get("id"))
    rows = []
    for i, res in zip(items, answer + [{}] * (len(items) - len(answer))):
        pinned = bool(i["version"])
        vulns = [v.get("id") for v in (res or {}).get("vulns", [])] if pinned else []
        scope = "product" if any(w == "requirements.txt" for w in i["where"]) or i["kind"] == "git" else "ci"  # product: what the application installs and the runtime it is built on; ci: test, measurement and research environments
        rows.append({**i, "scope": scope, "status": "unpinned" if not pinned else ("findings" if vulns else "none_known"), "advisories": vulns, "kb_classes": classes.get(i["name"].lower(), [])})
    return {"source": "OSV (api.osv.dev)", "items": rows, "summary": {"items": len(rows), "unpinned": sum(r["status"] == "unpinned" for r in rows), "with_findings": sum(r["status"] == "findings" for r in rows),
                                                                            "advisories": sum(len(r["advisories"]) for r in rows),
                                                                            "product_items": sum(r["scope"] == "product" for r in rows), "product_with_findings": sum(r["scope"] == "product" and r["status"] == "findings" for r in rows)}}


def markdown(rep: dict) -> str:
    out = ["# Prüfung der tatsächlich verwendeten Bibliotheksversionen", "", f"Quelle: {rep['source']}. Geprüft wird die genau festgelegte Version oder der genau festgelegte Commit; eine Anforderung ohne Version wird gemeldet, nicht geraten.", "",
           f"Einträge: {rep['summary']['items']}, ohne festgelegte Version: {rep['summary']['unpinned']}, mit Befund: {rep['summary']['with_findings']} ({rep['summary']['advisories']} Meldungen). "
           f"Davon Produkt (Anforderungsdatei der Anwendung und Laufzeit): {rep['summary']['product_items']} Einträge, {rep['summary']['product_with_findings']} mit Befund; der Rest sind Test-, Mess- und Forschungsumgebungen (`ci`), die nicht ausgeliefert werden.", "",
           "| Bereich | Art | Name | Version | Stand | Meldungen | Fundort |", "|---|---|---|---|---|---|---|"]
    for r in rep["items"]:
        out.append(f"| {r['scope']} | {r['kind']} | {r['name']} | {r['version'] or '-'} | {r['status']} | {', '.join(r['advisories'][:6]) or '-'} | {', '.join(sorted(set(r['where']))[:2])} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", default=str(ROOT / "research" / "reports" / "DEPENDENCY_AUDIT"))
    p.add_argument("--inventory", action="store_true")
    a = p.parse_args(argv)
    items = inventory()
    if a.inventory:
        print(json.dumps(items, ensure_ascii=False, indent=1))
        return 0
    kbp = ROOT / "research" / "upstream" / "failure_kb.json"
    rep = audit(items, kb=json.loads(kbp.read_text(encoding="utf-8")) if kbp.exists() else None)
    Path(a.out + ".json").write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    Path(a.out + ".md").write_text(markdown(rep), encoding="utf-8")
    print(json.dumps(rep["summary"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
