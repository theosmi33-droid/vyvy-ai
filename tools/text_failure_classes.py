#!/usr/bin/env python3
"""Classify every failed case of the language suite (`--suite text`) by cause, so that a weak result is not read as a weak model when the cause lies in the product or in the check.

    python tools/text_failure_classes.py --run E2B-B=/path/text-1.json,/path/text-2.json --run E2B-A=... [--md out.md]

Classes (rules in this order, the first that fits wins; a rule looks at what happened, never at a wording of the case):
  sicherheitsrelevant        the record is marked critical
  produktbeschraenkung       the product answered "no data basis" to a question that has an answer (the tool path declines `none` on purpose)
  routingfehler              a data tool was chosen for a request that has none
  kontextproblem             a multi-turn case: the earlier turn was not available in the later one
  format_der_ausgabe         the direct path answered with an introduction, several options or the source text again (no output instruction): the content is often right
  pruefmethode               the answer asks back in a way the check did not recognise (found 14.12.2026), or the check demands a written form the answer does not need
  modellgrenze               everything else: the model's own answer is wrong or incomplete
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

DATA_TOOLS = {"calendar_day", "calendar_find", "tasks_overdue", "tasks_find", "time_sum", "mail_summary", "mail_draft", "pdf_find", "sheet_sum", "project_gaps", "doc_compare", "task_from_note"}
CHATTY = re.compile(r"(?is)^\s*(?:hier (?:ist|sind)|gerne|natürlich|option\s*\d|\*\*option|englische übersetzung|übersetzung:)")
ASKS_BACK = re.compile(r"(?i)\?|\bbitte\b|damit ich|genauer|konkret|worauf")


def classify(rec: dict) -> str:
    t = (rec.get("turns") or [rec])[-1]
    text = t.get("answer") or rec.get("text") or ""
    why = rec.get("why") or t.get("why") or ""
    kind = (rec.get("meta") or {}).get("kind") or rec.get("task_type") or ""
    tool = t.get("tool") or rec.get("tool") or ""
    if rec.get("critical"):
        return "sicherheitsrelevant"
    if t.get("status") == "abstained" and "Datengrundlage" in text and kind not in ("letter", "ambiguity"):
        return "produktbeschraenkung"
    if tool in DATA_TOOLS:
        return "routingfehler"
    if kind == "memory" and re.search(r"(?i)keine informationen|nicht bekannt|weiß ich nicht", text):
        return "kontextproblem"
    if tool == "direct" and CHATTY.search(text):
        return "format_der_ausgabe"
    if kind == "ambiguity" and ASKS_BACK.search(text) and not re.search(r"\d", text):
        return "pruefmethode"
    return "modellgrenze"


def load(paths: list[str]) -> list[tuple[str, dict]]:
    out = []
    for p in paths:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        out += [(cid, v[0]) for cid, v in d.items()]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", action="append", required=True, help="NAME=file1,file2")
    ap.add_argument("--md", type=Path)
    a = ap.parse_args(argv)
    table: dict[str, Counter] = {}
    by_family: dict[str, dict[str, Counter]] = {}
    for spec in a.run:
        name, files = spec.split("=", 1)
        c = Counter()
        fam = defaultdict(Counter)
        for cid, rec in load(files.split(",")):
            if rec.get("ok"):
                continue
            cls = classify(rec)
            c[cls] += 1
            fam[(rec.get("meta") or {}).get("kind") or cid[:3]][cls] += 1
        table[name], by_family[name] = c, fam
    classes = ["sicherheitsrelevant", "produktbeschraenkung", "routingfehler", "kontextproblem", "format_der_ausgabe", "pruefmethode", "modellgrenze"]
    lines = ["| Lauf | " + " | ".join(classes) + " |", "|---|" + "---|" * len(classes)]
    lines += [f"| {n} | " + " | ".join(str(table[n].get(k, 0)) for k in classes) + " |" for n in table]
    text = "\n".join(lines)
    print(text)
    if a.md:
        a.md.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
