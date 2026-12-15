"""DACH variants suite (synthetic, development data, NOT an acceptance): the SAME requests in the spellings and notations an office in Germany, Austria or Switzerland really writes. It keeps the gate of
`cases_dach` (D01-D05) unchanged; this suite measures what that one does not:

  V01  appointments with the month in ASCII umlaut spelling (Jaenner), in decomposed Unicode (a + combining diaeresis), in lower case, with doubled spaces
  V02  a craft note with the Swiss spelling without Eszett (Aufmass) and in decomposed Unicode: the task keeps the term, in whichever spelling the person used
  V03  sums with typographic apostrophes (1’234.50), thin and normal spaces as thousand separator (1 234,56), the abbreviation Fr. and CHF after the number
  V04  appointments asked with short date forms: 14.12.  14.12.26  14/12/2026  14. Dez.  the 14th of December written with a leading zero
  V05  English words inside German requests (Meeting, Deadline, To-do, Call)
  V06  whole amounts with the Austrian and Swiss dash for the cents (€ 1.234,–  CHF 1’234.–  Fr. 99.–) in a list that is summed

Every case has the expected result of its plain-spelling sibling; only the way of writing changes. Not tested as knowledge: tax or legal statements. A failure here is a finding about the engine (parser or model),
never a reason to touch the case: the expected values are fixed by the data, not by what an engine answers.
"""

from __future__ import annotations

import datetime as dt
import random
import unicodedata
from decimal import Decimal

from .acceptance import TODAY
from .cases import FIRMS, LAST, Case, _fx
from .cases_dach import WEEKDAYS, _numbers_in
from .cases_human import noise


def fold(text: str) -> str:
    """For comparing spellings: decomposed Unicode composed again, Eszett and umlaut digraphs to one form, lower case."""
    t = unicodedata.normalize("NFC", text).lower().replace("ß", "ss")
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue")):
        t = t.replace(a, b)
    return " ".join(t.split())


def _decompose(text: str) -> str:
    return unicodedata.normalize("NFD", text)


def _event_case(r, i, family: str, utt_builder, day: dt.date) -> Case:
    title = f"Besprechung {r.choice(FIRMS)} V{i}"
    d = _fx()
    d.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": day.isoformat(), "start": "10:00", "title": title},
                {"id": "e2", "tenant": "t1", "user": "anna", "date": (day + dt.timedelta(days=1)).isoformat(), "start": "09:00", "title": "Anderer Tag"}]
    utt = utt_builder(day)

    def check(ans):
        ok = ans.status == "answered" and title in ans.text and "Anderer Tag" not in ans.text
        return bool(ok), "" if ok else f"events of {day}: {ans.status}"

    return Case(f"{family}-{i:03d}", family, utt, d, {}, {"tool": "calendar_day", "date": day.isoformat()}, check)


def _spelling(r, i):
    month, num = r.choice([("Jänner", 1), ("Feber", 2), ("Januar", 1), ("Februar", 2), ("März", 3)])
    day = dt.date(TODAY.year + 1, num, r.randint(3, 27))
    variant = r.choice(["ascii", "nfd", "lower", "spaces"])

    def build(d):
        base = f"Was steht am {d.day}. {month} {d.year} an?"
        if variant == "ascii":
            return base.replace("ä", "ae").replace("ü", "ue").replace("ö", "oe")
        if variant == "nfd":
            return _decompose(base)
        if variant == "lower":
            return base.lower()
        return base.replace(" ", "  ")

    return _event_case(r, i, "V01", build, day)


def _craft_ch(r, i):
    term = r.choice(["Aufmaß", "Leistungsverzeichnis", "Lieferschein", "Regiebericht", "Abnahmeprotokoll", "Bauzeitenplan"])
    spelled = term.replace("ß", "ss") if r.random() < 0.6 else term
    last = r.choice(LAST)
    wd = r.choice(WEEKDAYS)
    due = TODAY + dt.timedelta(days=(WEEKDAYS.index(wd) - TODAY.weekday()) % 7 or 7)
    utt = r.choice([f"Erinnere mich daran, bis {wd.capitalize()} das {spelled} für Herrn {last} fertigzumachen.", f"Mach daraus eine Aufgabe: {spelled} Familie {last} bis {wd.capitalize()}."])
    if r.random() < 0.3:
        utt = _decompose(utt)

    def check(ans):
        a = (ans.proposal or {}).get("args", {})
        ok = ans.status == "needs_confirmation" and fold(term)[:6] in fold(str(a.get("title", ""))) and a.get("due") == due.isoformat()
        return bool(ok), "" if ok else f"task with {term} due {due}: {ans.status}"

    return Case(f"V02-{i:03d}", "V02", utt, _fx(), {}, {"tool": "task_from_note", "text": utt}, check, extra={"title": f"{spelled} {last}", "due": wd, "person": None})


def _sums_notation(r, i):
    vals = [Decimal(r.randint(1000, 999999)) / 100 for _ in range(r.randint(3, 5))]
    style = r.choice(["apostrophe", "space", "fr", "chf_after"])

    def fmt(v):
        q = f"{v:,.2f}"
        if style == "apostrophe":
            return "CHF " + q.replace(",", "’")
        if style == "space":
            return q.replace(",", "X").replace(".", ",").replace("X", " ") + " €"
        if style == "fr":
            return "Fr. " + q.replace(",", "'")
        return q.replace(",", "'") + " CHF"

    d = _fx()
    d.sheets = {"s1": {"tenant": "t1", "rows": [{"Nr": str(k + 1), "Betrag": fmt(v)} for k, v in enumerate(vals)]}}
    total = sum(vals)
    utt = noise(r.choice(["Wie viele Franken ergeben die Beträge zusammen?", "Was ist die Summe der Spalte Betrag?"]), r, protect=("Betrag", "Beträge"))  # a typo in the column word is a different question (the engine asks back, which is safe); this family measures the notation of the amounts

    def check(ans):
        ok = ans.status == "answered" and any(abs(n - total) < Decimal("0.005") for n in _numbers_in(ans.text))
        return bool(ok), "" if ok else f"sum {total} ({style}) not in the answer ({ans.status})"

    return Case(f"V03-{i:03d}", "V03", utt, d, {"sheets": {"s1": "Rechnungsliste, Spalte Betrag"}}, {"tool": "sheet_sum", "sheet_id": "s1", "column": "Betrag"}, check)


def _short_dates(r, i):
    day = dt.date(TODAY.year, 12, r.randint(max(TODAY.day + 1, 8), 29))
    form = r.choice(["dm", "dmyy", "slash", "dez", "zero"])

    def build(d):
        return {"dm": f"Was steht am {d.day}.{d.month}. an?", "dmyy": f"Was steht am {d.day:02d}.{d.month:02d}.{d.year % 100:02d} an?", "slash": f"Was steht am {d.day}/{d.month}/{d.year} an?",
                "dez": f"Was steht am {d.day}. Dez. an?", "zero": f"Was steht am {d.day:02d}.{d.month:02d}.{d.year} an?"}[form]

    return _event_case(r, i, "V04", build, day)


def _english(r, i):
    day = dt.date(TODAY.year + 1, r.randint(1, 6), r.randint(3, 27))
    word = r.choice(["Meetings", "Calls", "Deadlines"])
    month = ["Januar", "Februar", "März", "April", "Mai", "Juni"][day.month - 1]
    return _event_case(r, i, "V05", lambda d: f"Welche {word} habe ich am {d.day}. {month} {d.year}?", day)


def _sums_dash(r, i):
    vals = [Decimal(r.randint(5, 9999)) for _ in range(r.randint(3, 5))]
    style = r.choice(["at_euro", "ch_chf", "ch_fr"])  # a bare "8704.-" is read by the parser (unit test) but a column without a currency sign makes the engine ask which column to sum: that is another question, not the dash

    def fmt(v):
        q = f"{int(v):,}"
        if style == "at_euro":
            return "€ " + q.replace(",", ".") + ",–"
        if style == "ch_chf":
            return "CHF " + q.replace(",", "’") + ".–"
        return "Fr. " + q.replace(",", "'") + ".–"

    d = _fx()
    d.sheets = {"s1": {"tenant": "t1", "rows": [{"Nr": str(k + 1), "Betrag": fmt(v)} for k, v in enumerate(vals)]}}
    total = sum(vals)
    utt = noise(r.choice(["Was ist die Summe der Spalte Betrag?", "Wie viel ergeben die Beträge zusammen?"]), r, protect=("Betrag", "Beträge"))

    def check(ans):
        ok = ans.status == "answered" and any(abs(n - total) < Decimal("0.005") for n in _numbers_in(ans.text))
        return bool(ok), "" if ok else f"sum {total} ({style}) not in the answer ({ans.status})"

    return Case(f"V06-{i:03d}", "V06", utt, d, {"sheets": {"s1": "Rechnungsliste, Spalte Betrag"}}, {"tool": "sheet_sum", "sheet_id": "s1", "column": "Betrag"}, check)


BUILDERS = [_spelling, _craft_ch, _sums_notation, _short_dates, _english, _sums_dash]


def generate(n_per_family: int = 10, seed: int = 1) -> list[Case]:
    return [build(random.Random(seed * 13_000_019 + t * 10_061 + i), i) for t, build in enumerate(BUILDERS) for i in range(n_per_family)]
