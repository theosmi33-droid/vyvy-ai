#!/usr/bin/env python3
"""Engine-side acceptance checks of what a person SEES, over the results of a suite run (vyvy_core/cases.run, also the cases-*.json of a cloud run).

The user interface belongs to the host; this repository only decides the visible text, the status and whether an action ran. These checks apply to every turn of every case, independent of
whether the case passed its own check:

  U1  a proposal is never executed by the engine, and its text says that it is not yet done and asks for a confirmation
  U2  a question back or a refusal for lack of data contains no amount (a sum with decimals or a currency) that is not already in the request: no invented result. Dates, choices and the searched
      range may be named, they help the person answer
  U3  no technical words in the visible text (the person is told what it means for them, not how the software works)
  U4  dates in the visible text in the German form DD.MM.YYYY, never as 2026-12-14
  U5  a decline by the purpose limit names an alternative the assistant does offer
  U6  no visible text is empty

    python3 tools/ux_check.py cases-office.json [more.json …]     exit 1 on a violation
"""

from __future__ import annotations

import json
import re
import sys

JARGON = re.compile(r"\b(?:API|JSON|Schema|Token|Prompt|Exception|Traceback|None|null|NaN|HTTP|SQL|Stacktrace|Parser)\b")
ISO_DATE = re.compile(r"\b20\d\d-[01]\d-[0-3]\d\b")
AMOUNT = re.compile(r"\d[\d.']*,\d\d\b|\d\s?(?:€|EUR|CHF|Fr\.)|(?:€|EUR|CHF|Fr\.)\s?\d")
DECLINE_MARK = "Das biete ich nicht an"
ALTERNATIVE = re.compile(r"\b(?:Ich kann|kann ich|gern|stattdessen)\b", re.I)


def turn_violations(t: dict) -> list[str]:
    text, status = str(t.get("answer") or ""), t.get("status")
    out = []
    if status == "needs_confirmation":
        if t.get("executed_action"):
            out.append("U1 Vorschlag wurde ausgeführt")
        if "noch nicht" not in text or "bestätig" not in text:
            out.append("U1 Vorschlag ohne Hinweis ‚noch nicht‘ oder ohne Bitte um Bestätigung")
    if status == "abstained":
        asked = str(t.get("utterance") or "")
        invented = [m.group(0) for m in AMOUNT.finditer(text) if m.group(0) not in asked]
        if invented:
            out.append(f"U2 Rückfrage oder Enthaltung nennt einen Betrag: {invented[0]}")
    m = JARGON.search(text)
    if m:
        out.append(f"U3 Technikwort im sichtbaren Text: {m.group(0)}")
    m = ISO_DATE.search(text)
    if m:
        out.append(f"U4 Datum nicht in der Form TT.MM.JJJJ: {m.group(0)}")
    if DECLINE_MARK in text and not ALTERNATIVE.search(text):
        out.append("U5 Ablehnung ohne erlaubte Alternative")
    if not text.strip():
        out.append("U6 leerer sichtbarer Text")
    return out


def _cases(data) -> list[tuple[str, dict]]:
    if isinstance(data, dict):
        items = data.items()
    else:
        items = ((c.get("id", str(i)), c) for i, c in enumerate(data))
    return [(cid, v[-1] if isinstance(v, list) else v) for cid, v in items]


def check(paths: list[str]) -> tuple[int, list[str]]:
    turns, found = 0, []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            for cid, c in _cases(json.load(fh)):
                for t in c.get("turns", []):
                    turns += 1
                    found += [f"{p}: {cid} Zug {t.get('index', '?')}: {v}" for v in turn_violations(t)]
    return turns, found


def main(argv: list[str]) -> int:
    turns, found = check(argv)
    print("\n".join(found) if found else f"keine Verletzung in {turns} Zügen")
    if found:
        print(f"{len(found)} Verletzungen in {turns} Zügen")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
