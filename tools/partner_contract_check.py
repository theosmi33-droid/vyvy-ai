#!/usr/bin/env python3
"""Contract check of the read adapters against the published API description of the partner application (generated client schema, TypeScript `schema.d.ts`).

The file is only READ (path given on the command line, not stored in this repository). For every interface the adapters of `vyvy_core/partner_http.py` and `vyvy_core/partner_data_http.py` use
under `/api/v1`, the check compares what the adapter sends (query names) and what it reads (fields of the answer) with the description. Interfaces outside `/api/v1` (older paths) are named as
"nicht im Vertrag": they cannot be checked from this file and are not claimed as integrated. A deviation means: the adapter would send a parameter the host does not know, or read a field
the host does not deliver; that is a defect of the adapter or of the contract, reported to the executor of the partner application, never silently adapted.

  python tools/partner_contract_check.py --schema <path to schema.d.ts> [--out report.json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# (method, path, query names the adapter sends, name of the list field of the answer or "" for an object, fields the adapter reads from one item/the object)
EXPECTED = [
    ("get", "/api/v1/tasks", {"scope", "status", "limit", "offset"}, "items", {"id", "title", "due_date", "status", "assigned_user"}),
    ("get", "/api/v1/zeit/entries", {"start", "end", "limit", "offset"}, "entries", {"id", "start_at", "duration_seconds"}),
    ("get", "/api/v1/projects/{project_id}", set(), "", {"name"}),
    ("get", "/api/v1/assistant/knowledge", {"q", "kinds", "limit"}, "hits", {"kind", "id", "title", "excerpt", "location", "date", "module"}),
]
OLDER_PATHS = ["/api/calendar/events", "/api/mailbox/mailbox/thread", "/api/upload-v2/mandate/datei", "/api/upload-v2/mandate/tabelle"]


def block(text: str, start: int) -> str:
    """The text of the braces that open at or after `start` (balanced); string literals are not special in this generated file."""
    i = text.index("{", start)
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
    return text[i:]


def keys(b: str) -> set[str]:
    out, depth = set(), 0
    for line in b.splitlines():
        s = line.strip()
        if depth == 1 and (m := re.match(r'"?([A-Za-z_][\w-]*)"?\??:', s)):
            out.add(m.group(1))
        depth += line.count("{") - line.count("}")
    return out


def operation(text: str, path: str, method: str) -> tuple[str, str] | None:
    m = re.search(rf'^    "{re.escape(path)}": \{{', text, re.M)
    if not m:
        return None
    b = block(text, m.end() - 1)
    om = re.search(rf'{method}: operations\["([^"]+)"\]', b)
    if not om:
        return None
    op = om.group(1)
    start = re.search(rf'^    {re.escape(op)}: \{{', text[text.index("export interface operations"):], re.M)
    ops_at = text.index("export interface operations")
    return op, block(text, ops_at + start.end() - 1) if start else ""


def check(text: str) -> list[dict]:
    rows = []
    for method, path, query, listfield, fields in EXPECTED:
        res = {"path": path, "method": method, "found": False, "problems": []}
        op = operation(text, path, method)
        if op is None:
            res["problems"].append("Pfad oder Methode nicht im Vertrag")
            rows.append(res)
            continue
        res["found"], res["operation"] = True, op[0]
        ob = op[1]
        qm = re.search(r"query\??: \{", ob)
        declared = keys(block(ob, qm.start())) if qm else set()
        unknown = sorted(query - declared)
        if unknown:
            res["problems"].append(f"Parameter, die der Adapter sendet und der Vertrag nicht kennt: {unknown}")
        sm = re.search(r'200: \{[\s\S]*?"application/json": components\["schemas"\]\["([^"]+)"\]', ob)
        if not sm:
            res["problems"].append("kein Antwortschema für 200 gefunden")
            rows.append(res)
            continue
        name = sm.group(1)
        res["response_schema"] = name
        cm = re.search(rf'^        {re.escape(name)}: \{{', text, re.M)
        sb = block(text, cm.end() - 1) if cm else ""
        top = keys(sb)
        if listfield:
            if listfield not in top:
                res["problems"].append(f"Antwort hat kein Feld {listfield}")
            else:
                am = re.search(rf'{listfield}\??: components\["schemas"\]\["([^"]+)"\]\[\]', sb)
                im = re.search(rf'^        {re.escape(am.group(1))}: \{{', text, re.M) if am else None
                item = keys(block(text, im.end() - 1)) if im else set()
                missing = sorted(fields - item)
                if missing:
                    res["problems"].append(f"Felder, die der Adapter liest und der Vertrag nicht liefert: {missing}")
        else:
            missing = sorted(fields - top)
            if missing:
                res["problems"].append(f"Felder, die der Adapter liest und der Vertrag nicht liefert: {missing}")
        rows.append(res)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--schema", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    text = Path(a.schema).read_text(encoding="utf-8")
    rows = check(text)
    older = [{"path": p, "in_schema": p in text} for p in OLDER_PATHS]
    rep = {"under_api_v1": rows, "older_paths": older, "deviations": sum(len(r["problems"]) for r in rows)}
    if a.out:
        Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in rows:
        print(("OK   " if not r["problems"] else "ABWEICHUNG ") + f"{r['method'].upper()} {r['path']}", *r["problems"], sep=" | ")
    for o in older:
        print(f"{'im Vertrag' if o['in_schema'] else 'nicht im Vertrag'}: {o['path']}")
    return 1 if rep["deviations"] else 0


if __name__ == "__main__":
    sys.exit(main())
