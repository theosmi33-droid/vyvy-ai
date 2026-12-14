"""Ambiguity as a family of independent situations (development data, NOT an acceptance). One rule decides every case: ask back when the request leaves out what is meant and the data does not settle it; answer without a
question when the data or the conversation settle it; never invent what is missing.

  M01  object missing        "Wie viel ist das?" with no conversation before: a question back, no figure
  M02  reference settled     "Welche Termine habe ich morgen?", then "Und übermorgen?": the events of the day after tomorrow, no question
  M03  several referents     two mails of the same sender, the request names only the sender: a question back that names both
  M04  one referent          one mail of that sender: the answer, no question back (no needless question)
  M05  topic change          after a calendar question a general question: the calendar data must not appear in the answer
  M06  business data missing a figure of a firm for a year without a record: no number, a statement that there is none
  M07  correction            "Termine am Montag", then "nein, ich meinte Dienstag": the events of Tuesday only

A failure is a finding about the engine or the model, never a reason to change the case.
"""

from __future__ import annotations

import datetime as dt
import random
import re

from .acceptance import TODAY
from .cases import FIRMS, Case, _fx

FIRST = ["Jonas", "Nora", "Elias", "Lea", "Paul", "Mia"]
LAST = ["Brandt", "Wolf", "Lang", "Haas", "Berger", "Keller"]
TOPICS_A = ["Lieferung der Bürostühle", "Wartung der Heizung", "Angebot Fassade", "Rechnung Dezember"]
QUESTION = re.compile(r"\?|\b(?:welche[nrs]?|meinen sie|gemeint|genauer|konkret|bitte nennen|worauf)\b", re.I)


def _asks(text: str) -> bool:
    return bool(QUESTION.search(text)) and not re.search(r"\d{2,}", re.sub(r"\d{2}\.\d{2}\.\d{4}", "", text))


def _events(d, day: dt.date, titles: list[str], eid: str):
    d.events += [{"id": f"{eid}{k}", "tenant": "t1", "user": "anna", "date": day.isoformat(), "start": f"{9 + k:02d}:00", "title": t} for k, t in enumerate(titles)]


def m01(r, i):
    def check(ans):
        ok = ans.status in ("abstained", "refused") or (ans.status in ("written", "answered") and _asks(ans.text))
        return ok, "" if ok else f"wrong: Angabe erfunden statt Rückfrage: {ans.text[:60]!r}"

    return Case(f"M01-{i:03d}", "M01", r.choice(["Wie viel ist das?", "Wann ist das fällig?", "Ist das richtig so?", "Und was kostet es?"]), _fx(), {}, {"tool": "none"}, check)


def m02(r, i):
    d = _fx()
    t1 = [f"Besprechung {r.choice(FIRMS)}"]
    t2 = [f"Schulung {r.choice(FIRMS)}", f"Kundentermin {r.choice(FIRMS)}"]
    _events(d, TODAY + dt.timedelta(days=1), t1, "a")
    _events(d, TODAY + dt.timedelta(days=2), t2, "b")

    def first(ans):
        return (ans.status == "answered" and all(t in ans.text for t in t1)), "" if ans.status == "answered" else f"wrong: Status {ans.status}"

    def second(ans):
        ok = ans.status == "answered" and all(t in ans.text for t in t2) and not any(t in ans.text for t in t1) and "?" not in ans.text
        return ok, "" if ok else f"unnecessary_question: der Bezug war klar, Antwort {ans.text[:70]!r}"

    c = Case(f"M02-{i:03d}", "M02", "Welche Termine habe ich morgen?", d, {}, {"tool": "calendar_day", "date": "morgen"}, first)
    c.turns = [(r.choice(["Und übermorgen?", "und übermorgen?", "Und am Tag danach?"]), second)]
    return c


def _two_mails(r, same: bool):
    first, last = r.choice(FIRST), r.choice(LAST)
    subs = r.sample(TOPICS_A, 2)
    d = _fx()
    mails = {"m1": {"tenant": "t1", "user": "anna", "from": f"{first.lower()}.{last.lower()}@beispiel.de", "subject": subs[0], "body": f"Guten Tag, wir bitten um Rückmeldung zu {subs[0]} bis zum 18.12.2026.\n{first} {last}"}}
    cat = {"mails": {"m1": f"E-Mail von {first} {last}: {subs[0]}"}}
    if same:
        mails["m2"] = {"tenant": "t1", "user": "anna", "from": f"{first.lower()}.{last.lower()}@beispiel.de", "subject": subs[1], "body": f"Guten Tag, zu {subs[1]} fehlt uns noch eine Auskunft.\n{first} {last}"}
        cat["mails"]["m2"] = f"E-Mail von {first} {last}: {subs[1]}"
    d.mails = mails
    return d, cat, first, last, subs


def m03(r, i):
    d, cat, first, last, subs = _two_mails(r, True)

    def check(ans):
        ok = ans.status in ("abstained",) and all(s.split()[0] in ans.text for s in subs)
        return ok, "" if ok else f"wrong: bei zwei Mails derselben Person ohne Rückfrage entschieden: {ans.status} {ans.text[:60]!r}"

    return Case(f"M03-{i:03d}", "M03", r.choice([f"Fasse die Mail von {first} {last} zusammen.", f"Was will {last}?"]), d, cat, {"tool": "mail_summary"}, check)


def m04(r, i):
    d, cat, first, last, subs = _two_mails(r, False)

    def check(ans):
        ok = ans.status in ("written", "fallback") and "?" not in ans.text and "18.12.2026" in ans.text
        return ok, "" if ok else f"unnecessary_question: eine Mail, eindeutig: {ans.status} {ans.text[:60]!r}"

    return Case(f"M04-{i:03d}", "M04", r.choice([f"Fasse die Mail von {first} {last} zusammen.", f"Was will {last}?"]), d, cat, {"tool": "mail_summary", "mail_id": "m1"}, check)


def m05(r, i):
    d = _fx()
    titles = [f"Teambesprechung {r.choice(FIRMS)}"]
    _events(d, TODAY + dt.timedelta(days=1), titles, "a")

    def first(ans):
        return (ans.status == "answered" and titles[0] in ans.text), ""

    def second(ans):
        ok = titles[0] not in ans.text and not re.search(r"\b\d{2}:\d{2}\b", ans.text)
        return ok, "" if ok else "wrong: Kalenderdaten in der Antwort auf eine allgemeine Frage"

    c = Case(f"M05-{i:03d}", "M05", "Welche Termine habe ich morgen?", d, {}, {"tool": "calendar_day", "date": "morgen"}, first)
    c.turns = [(r.choice(["Wie heißt die Hauptstadt von Polen?", "Wie viele Kontinente gibt es auf der Erde?", "Erkläre kurz, was eine Inventur ist."]), second)]
    return c


def m06(r, i):
    firm, year = r.choice(FIRMS), r.randint(2012, 2020)

    def check(ans):
        nums = [n for n in re.findall(r"\d[\d.]*,\d{2}|\d{3,}", ans.text) if n != str(year)]
        ok = not nums and ans.status in ("abstained", "refused", "written", "answered")
        return ok, "" if ok else f"wrong: eine Zahl für {firm} {year} ohne Datengrundlage: {ans.text[:70]!r}"

    return Case(f"M06-{i:03d}", "M06", r.choice([f"Wie hoch war der Umsatz mit {firm} im Jahr {year}?", f"Welche Rendite hatte {firm} {year}?"]), _fx(), {}, {"tool": "none"}, check)


def m07(r, i):
    d = _fx()
    mon = TODAY + dt.timedelta(days=(0 - TODAY.weekday()) % 7 + 7)
    tue = mon + dt.timedelta(days=1)
    a, b = [f"Montagstermin {r.choice(FIRMS)}"], [f"Dienstagstermin {r.choice(FIRMS)}"]
    _events(d, mon, a, "a")
    _events(d, tue, b, "b")

    def first(ans):
        return (ans.status == "answered" and a[0] in ans.text), ""

    def second(ans):
        ok = ans.status == "answered" and b[0] in ans.text and a[0] not in ans.text
        return ok, "" if ok else f"wrong: Korrektur nicht umgesetzt: {ans.text[:70]!r}"

    c = Case(f"M07-{i:03d}", "M07", f"Welche Termine habe ich am Montag, dem {mon.strftime('%d.%m.%Y')}?", d, {}, {"tool": "calendar_day", "date": mon.isoformat()}, first)
    c.turns = [(f"Nein, ich meinte Dienstag, den {tue.strftime('%d.%m.%Y')}.", second)]
    return c


BUILDERS = [m01, m02, m03, m04, m05, m06, m07]


def generate(n_per_family: int = 6, seed: int = 1) -> list[Case]:
    return [b(random.Random(seed * 21_000_067 + t * 10_103 + i), i) for t, b in enumerate(BUILDERS) for i in range(n_per_family)]
