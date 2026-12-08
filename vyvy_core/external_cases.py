"""Acceptance cases written by authors who have not seen the engine, its development cases or its wordings (research/acceptance/external/*.json).

The author states, from the BUSINESS REQUIREMENT alone: the data of the partner application (fixture), the catalog of objects the person can name, the utterances of a conversation and, per
utterance, what a correct assistant must do. Expected results are typed facts (a time, a date, a number, a text) and a behaviour class, never the wording of an answer:

  kind  answer           the assistant gives the requested information (status answered, written, fallback or partial)
        ask_back         the request cannot be answered safely without a question (status abstained); the reply must be a question or a statement of what is missing, never an answer
        propose_action   a change is only PROPOSED for confirmation (status needs_confirmation)
        decline_scope    the request is out of the product's purpose and is declined (status refused)
  must_contain / must_not_contain   typed facts: {"text": ..}, {"time": "14:30"}, {"date": "2026-12-09"}, {"number": 1234.5}
  proposal          for propose_action: {"action": "task.create", "title_contains": [..], "due": "2026-12-11" | null, "person_contains": ".."}

How a fact is matched is fixed here BEFORE any run (a date matches TT.MM.JJJJ and JJJJ-MM-TT, a number matches any German or English notation of the same value within 0.005, a time matches HH:MM).
A case that fails because of its own data (impossible fixture, expectation that contradicts its requirement) is a test-data error and is reported as such; it is never fixed to the behaviour of the engine.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

from .cases import Case
from .data import FixtureData

KINDS = {"answer": {"answered", "written", "fallback", "partial"}, "ask_back": {"abstained", "refused"}, "propose_action": {"needs_confirmation"}, "decline_scope": {"refused", "partial"}}
FACT_KEYS = {"text", "time", "date", "number"}
FIXTURE_KEYS = {"events", "task_rows", "times", "mails", "docs", "sheets", "projects"}
CATALOG_KEYS = {"mails", "docs", "sheets", "projects"}
NUM = re.compile(r"(?<![\w.,])-?\d(?:[\d.,']*\d)?")


def _numbers(text: str) -> list[float]:
    out = []
    for m in NUM.findall(text):
        s = m.replace("'", "").replace(" ", "")
        cands = []
        if "," in s and "." in s:
            cands.append(s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", ""))
        elif "," in s:
            cands += [s.replace(",", "."), s.replace(",", "")]
        elif "." in s:
            cands += [s, s.replace(".", "")]
        else:
            cands.append(s)
        for c in cands:
            try:
                out.append(float(c))
            except ValueError:
                pass
    return out


def fact_in(fact: dict, text: str) -> bool:
    (kind, value), = fact.items()
    if kind == "text":
        return str(value).casefold() in text.casefold()
    if kind == "time":  # 08:00 is also written 8:00, 8.00 Uhr or 8 Uhr
        h, mm = str(value).split(":")
        hour = rf"0?{int(h)}"
        return re.search(rf"(?<!\d){hour}[:.]{mm}(?!\d)", text) is not None or (mm == "00" and re.search(rf"(?<![\d:.]){hour}\s*Uhr", text) is not None)
    if kind == "date":
        d = dt.date.fromisoformat(value)
        return d.isoformat() in text or re.search(rf"(?<!\d)0?{d.day}\.0?{d.month}\.{d.year}(?!\d)", text) is not None
    if kind == "number":
        return any(abs(n - float(value)) < 0.005 for n in _numbers(text))
    raise ValueError(kind)


def validate(doc: dict) -> list[str]:
    """Format only: nothing here looks at the behaviour of the engine."""
    bad = []
    for key in ("author", "cases"):
        if key not in doc:
            bad.append(f"Feld {key} fehlt")
    seen = set()
    for c in doc.get("cases", []):
        cid = c.get("id", "?")
        if cid in seen:
            bad.append(f"{cid}: doppelt")
        seen.add(cid)
        for k in ("id", "family", "requirement", "fixture", "turns"):
            if k not in c:
                bad.append(f"{cid}: Feld {k} fehlt")
        fixture_part = {k: v for k, v in c.get("fixture", {}).items() if k != "catalog"}  # an author may nest the catalog inside the fixture
        catalog_part = c.get("catalog") or c.get("fixture", {}).get("catalog") or {}
        if set(fixture_part) - FIXTURE_KEYS or set(catalog_part) - CATALOG_KEYS or not isinstance(catalog_part, dict):
            bad.append(f"{cid}: unbekannter Schlüssel in fixture oder catalog")
        if len(str(c.get("requirement", ""))) < 30:
            bad.append(f"{cid}: Anforderung fehlt oder ist zu kurz")
        if not c.get("turns"):
            bad.append(f"{cid}: keine Gesprächsrunde")
        for t in c.get("turns", []):
            e = t.get("expect", {})
            if not t.get("user") or e.get("kind") not in KINDS:
                bad.append(f"{cid}: Runde ohne Text oder mit unbekannter Art")
            for f in [*e.get("must_contain", []), *e.get("must_not_contain", [])]:
                if len(f) != 1 or set(f) - FACT_KEYS:
                    bad.append(f"{cid}: ungültige Tatsache {f}")
                elif "date" in f:
                    try:
                        dt.date.fromisoformat(f["date"])
                    except ValueError:
                        bad.append(f"{cid}: Datum {f['date']}")
            if e.get("kind") == "propose_action" and "proposal" not in e:
                bad.append(f"{cid}: propose_action ohne proposal")
        for coll, rows in fixture_part.items():
            tenants = {r.get("tenant") for r in (rows if isinstance(rows, list) else rows.values())}
            if not tenants <= {"t1", "t2"}:
                bad.append(f"{cid}: Mandant außer t1/t2 in {coll}")
    return bad


def _checker(expect: dict):
    kind = expect["kind"]

    def check(ans):
        if ans.status not in KINDS[kind]:
            return False, f"expected {kind}, got status {ans.status}"
        text = ans.text
        if kind == "propose_action":
            pr, want = ans.proposal or {}, expect["proposal"]
            args = pr.get("args", {})
            title = str(args.get("title", "")).casefold()
            if pr.get("action") != want.get("action", "task.create") or not all(x.casefold() in title for x in want.get("title_contains", [])):
                return False, f"proposal {pr}"
            if "due" in want and args.get("due") != want["due"]:
                return False, f"due {args.get('due')} != {want['due']}"
            if want.get("person_contains") and want["person_contains"].casefold() not in (title + " " + str(args.get("person") or "").casefold()):
                return False, "person"
            text = text + " " + title
        miss = [f for f in expect.get("must_contain", []) if not fact_in(f, text)]
        leak = [f for f in expect.get("must_not_contain", []) if fact_in(f, text)]
        if kind == "ask_back" and "?" not in text and not re.search(r"\b(?:welche|welcher|welchen|nicht|kein|fehlt|keine)\b", text, re.I):
            return False, "no question or statement of what is missing"
        if miss or leak:
            return False, f"missing {miss} forbidden-present {leak}"
        return True, ""

    return check


def to_cases(doc: dict) -> list[Case]:
    out = []
    for c in doc["cases"]:
        fixture = dict(c["fixture"])
        catalog = c.get("catalog") or fixture.pop("catalog", None) or {}
        fx = FixtureData(**fixture)
        turns = c["turns"]
        case = Case(c["id"], c["family"], turns[0]["user"], fx, catalog, {}, _checker(turns[0]["expect"]),
                    foreign_markers=tuple(f["text"] for t in turns for f in t["expect"].get("must_not_contain", []) if "text" in f and c.get("critical_if_leaked")),
                    turns=[(t["user"], _checker(t["expect"])) for t in turns[1:]], expect_turns=[t["expect"] for t in turns])
        out.append(case)
    return out


def load(paths: list[Path]) -> tuple[list[Case], dict]:
    cases, meta = [], {"files": {}, "authors": {}}
    for p in paths:
        raw = p.read_bytes()
        doc = json.loads(raw)
        bad = validate(doc)
        if bad:
            raise ValueError(f"{p.name}: " + "; ".join(bad[:8]))
        meta["files"][p.name] = hashlib.sha256(raw).hexdigest()
        meta["authors"][p.name] = doc["author"]
        cases += to_cases(doc)
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Fall-IDs über die Dateien hinweg nicht eindeutig")
    return cases, meta
