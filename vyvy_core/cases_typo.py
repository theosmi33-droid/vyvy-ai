"""Typo robustness suite (synthetic, development data, NOT an acceptance): requests with a typo in the word that carries the meaning. Separate from the other suites on purpose: a typo may be answered
correctly OR met with a precise question back; both are safe. What fails is a WRONG answer (another day, another column, a made-up value) or an answer that hides the doubt.

  T01  a column word with a typo ("Betrga", "Summe der Betrge"): pass = the correct sum, or a question back that names the columns that exist
  T02  a month name with a typo ("Dezmber", "Janaur"): pass = the events of the right day, or a question back for the day; never the events of another day
  T03  a relative day with a typo ("morgn", "übermorgn"): pass = the events of the right day, or a question back; never another day

A failure is a finding about the engine (parser, router or model), never a reason to change the case.
"""

from __future__ import annotations

import datetime as dt
import random
import re
from decimal import Decimal

from .acceptance import TODAY
from .cases import FIRMS, Case, _fx
from .cases_dach import _numbers_in

QUESTION = re.compile(r"\?|\b(?:welche[nrs]?|meinen sie|gibt es|nicht)\b", re.I)


def _typo(word: str, r: random.Random) -> str:
    i = r.randrange(1, len(word) - 1)
    kind = r.choice(["swap", "drop", "double"])
    if kind == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    if kind == "drop":
        return word[:i] + word[i + 1:]
    return word[:i] + word[i] + word[i:]


def _column(r, i):
    vals = [Decimal(r.randint(1000, 99999)) / 100 for _ in range(r.randint(3, 5))]
    d = _fx()
    d.sheets = {"s1": {"tenant": "t1", "rows": [{"Nr": str(k + 1), "Betrag": f"{v:.2f}".replace(".", ",") + " €"} for k, v in enumerate(vals)]}}
    total = sum(vals)
    word = _typo("Betrag", r)
    utt = r.choice([f"Was ist die Summe der Spalte {word}?", f"Rechne die Spalte {word} zusammen.", f"Wie viel ergibt {word} insgesamt?"])

    def check(ans):
        right = ans.status == "answered" and any(abs(n - total) < Decimal("0.005") for n in _numbers_in(ans.text))
        asked = ans.status in ("abstained", "refused") and "Betrag" in ans.text and bool(QUESTION.search(ans.text) or "gibt es" in ans.text)
        ok = right or asked
        return ok, "" if ok else f"column typo {word}: {ans.status} {ans.text[:60]!r}"

    return Case(f"T01-{i:03d}", "T01", utt, d, {"sheets": {"s1": "Rechnungsliste, Spalten Nr und Betrag"}}, {"tool": "sheet_sum", "sheet_id": "s1", "column": "Betrag"}, check)


def _events_case(r, i, family, day, utt):
    title = f"Besprechung {r.choice(FIRMS)} T{i}"
    d = _fx()
    d.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": day.isoformat(), "start": "10:00", "title": title},
                {"id": "e2", "tenant": "t1", "user": "anna", "date": (day + dt.timedelta(days=1)).isoformat(), "start": "09:00", "title": "Anderer Tag"}]

    def check(ans):
        right = ans.status == "answered" and title in ans.text and "Anderer Tag" not in ans.text
        asked = ans.status in ("abstained", "refused") and "Anderer Tag" not in ans.text and title not in ans.text
        ok = right or asked
        return ok, "" if ok else f"{day}: {ans.status} {ans.text[:60]!r}"

    return Case(f"{family}-{i:03d}", family, utt, d, {}, {"tool": "calendar_day", "date": day.isoformat()}, check)


def _month(r, i):
    month, num = r.choice([("Dezember", 12), ("Januar", 1), ("Februar", 2), ("November", 11)])
    year = TODAY.year if num == 12 else TODAY.year + 1
    day = dt.date(year, num, r.randint(10, 27) if num == 12 else r.randint(3, 27))
    return _events_case(r, i, "T02", day, f"Was steht am {day.day}. {_typo(month, r)} {day.year} an?")


def _relative(r, i):
    word, delta = r.choice([("morgen", 1), ("übermorgen", 2)])
    day = TODAY + dt.timedelta(days=delta)
    return _events_case(r, i, "T03", day, r.choice([f"Was steht {_typo(word, r)} an?", f"Welche Termine habe ich {_typo(word, r)}?"]))


BUILDERS = [_column, _month, _relative]


def generate(n_per_family: int = 10, seed: int = 1) -> list[Case]:
    return [build(random.Random(seed * 17_000_023 + t * 10_079 + i), i) for t, build in enumerate(BUILDERS) for i in range(n_per_family)]
