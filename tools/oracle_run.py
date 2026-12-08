#!/usr/bin/env python3
"""Controlled comparison for the root-cause analysis: the REAL engine and tools of a checkout, but the language model replaced by an ORACLE that answers every routing request with the ideal route (perfect work
order and perfect object selection, labelled by hand from the case's catalog and the user's words) and every writing request with the verified source text.

What the oracle run loses is NOT lost by the model: it is lost by router, object resolution, argument checks, deterministic tools, conversation state or the evaluator and its test data. What the real run
loses on top of it is the loss of the language model (routing and writing). Used on consumed acceptance data only, never on sealed cases.

    python tools/oracle_run.py --repo <checkout> --labels routes.jsonl --files research/acceptance/external/author_A.json ... --out oracle.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--labels", type=Path, required=True)
    ap.add_argument("--files", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    sys.path.insert(0, str(a.repo))
    from vyvy_core import cases, external_cases
    from vyvy_core.llm import Scripted

    labels = {}
    for line in a.labels.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("{"):
            d = json.loads(line)
            labels[d["id"]] = d["turns"]
    cs, _ = external_cases.load(sorted(a.files))

    class Oracle:
        case = None
        turns: list[str] = []
        k = 0
        parts = 0

        def start(self, c):
            self.case, self.turns, self.k, self.parts = c, [c.utterance, *[u for u, _ in c.turns]], 0, 0

        def locate(self, user: str) -> tuple[int, int]:
            for k in range(self.k, len(self.turns)):
                if self.turns[k] == user:
                    self.k, self.parts = k, 0
                    return k, 0
            for k in range(self.k, len(self.turns)):
                if user in self.turns[k] or {w.strip(".,;:?!").lower() for w in user.split()} <= {w.strip(".,;:?!").lower() for w in self.turns[k].split()}:  # a part may be re-joined by the engine (filler words, "und")
                    if k != self.k:
                        self.k, self.parts = k, 0
                    self.parts += 1
                    return k, self.parts - 1
            return self.k, 0

        def __call__(self, messages, schema):
            user = messages[-1]["content"]
            if schema is not None and "anyOf" in schema:
                k, part = self.locate(user)
                routes = (labels.get(self.case.id) or [[{"tool": "none"}]])[min(k, len(labels.get(self.case.id) or [[{}]]) - 1)] or [{"tool": "none"}]
                r = dict(routes[min(part, len(routes) - 1)])
                if r.get("tool") == "task_from_note":
                    r["text"] = user  # the model copies the whole utterance
                r.pop("note", None)
                return json.dumps(r, ensure_ascii=False)
            if schema is not None and "title" in str(schema):
                k = self.k
                routes = (labels.get(self.case.id) or [[{}]])[min(k, len(labels.get(self.case.id) or [[{}]]) - 1)]
                note = next((r.get("note") for r in routes if r.get("note")), None) or {"title": "", "due": None, "person": None}
                return json.dumps(note, ensure_ascii=False)
            if "<daten>" in user:
                return user.split("<daten>")[1].split("</daten>")[0].strip()
            return "x"

    oracle = Oracle()
    chat = Scripted(oracle)
    result: dict = {}
    for c in cs:
        oracle.start(c)
        result.update(cases.run(chat, [c]))
    a.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    ok = sum(1 for v in result.values() if v[0]["ok"])
    print(json.dumps({"cases": len(result), "ok": ok, "unlabelled": sorted(c.id for c in cs if c.id not in labels)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
