"""Deterministic office tools. Numbers, dates, sums, deadlines, lists and references come from here, never from the language model.

Each tool gets the identity, the data provider and today's date from the CODE (the model supplies only a tool name and plain arguments), validates its arguments strictly
and returns a ToolResult: German text where the answer is exact, the facts and sources behind it, and an abstention reason where the data are missing. Tools that need
a written answer (summary, draft, explanation) hand their facts to the language model and the result is checked against them (verify.py).
"""

from __future__ import annotations

import ast
import datetime as dt
import functools
import operator
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from simpleeval import InvalidExpression, SimpleEval

from . import angaben as A
from . import catalog as C
from . import zahlformat as Z
from .auth import Identity
from .data import PartnerData

WEEKDAYS = list(A.WOCHENTAGE)


@dataclass
class ToolResult:
    ok: bool = True
    text_de: str = ""  # exact answer when the tool is deterministic
    facts: list[str] = field(default_factory=list)  # statements the answer may use (each traceable)
    sources: list[str] = field(default_factory=list)
    allowed_text: str = ""  # the raw source text numbers and dates of a written answer must come from
    needs_llm: bool = False
    abstain: str | None = None
    proposed_action: dict | None = None  # needs a confirmation of exactly these data
    data: dict = field(default_factory=dict)


def de_date(d: dt.date) -> str:
    return f"{WEEKDAYS[d.weekday()]}, {d.day:02d}.{d.month:02d}.{d.year}"


_DASH_CENTS = re.compile(r"([+-]?\d[\d.,' ]*\d|\d)\s*[.,]\s*[\u2013\u2014-]{1,2}")
_CURRENCY = re.compile(r"(?i)€|\$|\b(?:eur|euro|chf|usd|franken)\b|\bs?fr\.(?=\s*[\d-])")


def parse_amount(value) -> Decimal | None:
    """An amount in the way DACH offices write it, or None when it is not unambiguous (never a guess): German and Austrian 1.234,56 and € 1.234,56, Swiss CHF 1'234.50 and 1’234.50 (apostrophe or space as the
    thousands sign, point as the decimal sign), plain 1234.5, a minus sign in front. With both separators the LAST one is the decimal sign. A single comma is the decimal sign; a single point is a thousands
    sign only in the shape 1.234 (three digits after it, one to three before) and not in a Swiss notation, otherwise a decimal point."""
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    s = _CURRENCY.sub("", str(value)).strip().replace("\u2019", "'").replace("\u00a0", " ").replace("\u202f", " ").replace("\u2212", "-")
    m = _DASH_CENTS.fullmatch(s)  # Austrian and Swiss "1.234,–" and "1'234.–": a dash in place of the cents means no cents (a whole amount), never a minus sign
    if m:
        s = m.group(1)
    if not s or re.search(r"[^0-9.,' +-]", s):
        return None
    swiss = "'" in s or bool(re.search(r"\d \d{3}(?!\d)", s))
    s = s.replace("'", "").replace(" ", "")
    if not re.fullmatch(r"[+-]?[\d.,]*\d[\d.,]*", s):
        return None
    neg = s.startswith("-")
    s = s.lstrip("+-")
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        thou = "." if dec == "," else ","
        if s.count(dec) != 1 or s.rfind(thou) > s.rfind(dec):
            return None
        s = s.replace(thou, "").replace(dec, ".")
    elif "," in s:
        parts = s.split(",")
        if len(parts) == 2:
            s = parts[0] + "." + parts[1]
        elif all(len(x) == 3 for x in parts[1:]) and 1 <= len(parts[0]) <= 3:
            s = "".join(parts)  # 1,234,567
        else:
            return None
    elif "." in s:
        parts = s.split(".")
        if len(parts) > 2:
            if not (all(len(x) == 3 for x in parts[1:]) and 1 <= len(parts[0]) <= 3):
                return None
            s = "".join(parts)
        elif len(parts[1]) == 3 and 1 <= len(parts[0]) <= 3 and not swiss:
            s = "".join(parts)  # German 1.234 is one thousand two hundred thirty-four
    try:
        out = Decimal(s)
    except InvalidOperation:
        return None
    return -out if neg else out


def money_like(value) -> bool:
    """A cell that is an amount of money in the notation of one of the three countries: readable without a guess, and written with two decimals or a currency sign or code (a plain whole number may be an item number)."""
    text = str(value).strip()
    return parse_amount(text) is not None and bool(re.search(r"(?i)[.,]\d{2}(?!\d)|€|\bchf\b|\beur(?:o)?\b|\bs?fr\.", text))


def swiss_style(values) -> bool:
    return any("'" in str(v) or "’" in str(v) or re.search(r"(?i)\bchf\b|\bs?fr\.", str(v)) for v in values)


def ch_number(x: Decimal) -> str:
    """1'234.56 (Swiss) from a Decimal."""
    return f"{x:,.2f}".replace(",", "'")


def de_number(x: Decimal, unit: str = "") -> str:
    x = x.quantize(Decimal("0.01"), ROUND_HALF_UP) if isinstance(x, Decimal) else x  # kaufmännisch gerundet: 0,125 ist 0,13 (die Standardrundung von Decimal rundet zur geraden Ziffer: 0,12)
    s = f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    s = s[:-3] if s.endswith(",00") else s
    return f"{s} {unit}".strip()


def local_today(now: dt.datetime | None = None, tz: str = "Europe/Berlin") -> dt.date:
    """Today's date in the tenant's time zone, never the host's: a host that runs on UTC would answer "heute" with yesterday between 00:00 and 01:00 (02:00 in summer) local time.
    `now` must be timezone-aware (UTC when omitted)."""
    from zoneinfo import ZoneInfo

    moment = now or dt.datetime.now(dt.timezone.utc)
    if moment.tzinfo is None:
        raise ValueError("local_today needs a timezone-aware datetime")
    return moment.astimezone(ZoneInfo(tz)).date()


def resolve_day(token: str | None, today: dt.date) -> dt.date | None:
    t = (token or "").strip().lower()
    rel = {"heute": 0, "morgen": 1, "übermorgen": 2, "uebermorgen": 2, "gestern": -1}
    if t in rel:
        return today + dt.timedelta(days=rel[t])
    names = {n.lower(): i for i, n in enumerate(WEEKDAYS)}
    if t in names:  # a weekday name means its next occurrence after today
        return today + dt.timedelta(days=(names[t] - today.weekday()) % 7 or 7)
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    if re.fullmatch(r"[a-zäöüß]{4,12}", t):  # a typo or a dialect form of a relative word the model copied from the text ("heut", "heit", "morgn"): read by the code with a similarity bar, same first letter
        import difflib

        hit = difflib.get_close_matches(t, [*rel, *names], n=1, cutoff=0.66)
        if hit and hit[0][0] == t[0]:
            return resolve_day(hit[0], today)
    return None


def calendar_day(who: Identity, data: PartnerData, today: dt.date, date: str | None = None, **_) -> ToolResult:
    day = resolve_day(date, today)
    if day is None:
        return ToolResult(ok=False, abstain=f"Das Datum „{date}“ kann ich nicht eindeutig lesen.")
    events = data.calendar(who, day)
    if not events:
        return ToolResult(text_de=f"Für {de_date(day)} sind keine Termine eingetragen.", sources=[f"Kalender {day.isoformat()}"], data={"date": day.isoformat(), "events": []})
    lines = [f"{e['start']} Uhr: {e['title']}" for e in events]
    return ToolResult(text_de=f"Termine am {de_date(day)}:\n" + "\n".join(lines), facts=lines, sources=[f"Kalender {day.isoformat()}, Termin {e['id']}" for e in events],
                      data={"date": day.isoformat(), "events": [e["id"] for e in events]})


def calendar_find(who: Identity, data: PartnerData, today: dt.date, query: str | None = None, utterance: str | None = None, **_) -> ToolResult:
    """"Wann ist mein Termin mit Frau Jansen?": the next appointments (from 14 days back to 180 days ahead) whose title contains a word of the query. The day is not needed."""
    if not (query or "").strip() and utterance and len(date_cues(utterance, today)) == 1 and not re.search(r"[A-ZÄÖÜ]\w{2,}\s+(?:mit|bei)\b|\bmit\s+(?:herrn?|frau)\b", utterance):
        query = date_cues(utterance, today)[0].isoformat()  # the model chose the search but named nothing to search for: the one day the person named is the question (measured on ARM: V05-001, V05-002)
    day_cues = date_cues(query or "", today)  # "Vorstellungsgespräch morgen": the day word is a filter of the search, never a word that must stand in the title (a smaller model puts it into the query)
    day_words = {_fold(m.group(0)) for m in _DATE_CUES.finditer(query or "")}
    month_words = {_fold(k).rstrip(".") for k in _MONTH}
    rest = query or ""
    if day_cues:  # every span the date reader recognised ("übernächsten Freitag", "in drei Tagen", "9. Dez.") describes the day, not the title
        for rx, _ in _HUMAN_DATES:
            rest = rx.sub(" ", rest)
        rest = _DATE_CUES.sub(" ", rest)
    words = [_fold(w) for w in re.findall(r"\w{3,}", rest.lower()) if _fold(w) not in _FIND_STOP and (not day_cues or (_fold(w) not in day_words and _fold(w) not in month_words and not w.isdigit()))]
    if not words and len(day_cues) == 1:  # the query only names the date ("Termine, 13. Februar 2027"): that is a question for the day, not a title search (measured: D02-001, V01-001 routed here)
        return calendar_day(who, data, today, date=day_cues[0].isoformat())
    if not words:
        return ToolResult(ok=False, abstain="Wonach soll ich suchen? Bitte nennen Sie ein Stichwort oder einen Namen aus dem Termin.")
    start, end = today - dt.timedelta(days=14), today + dt.timedelta(days=180)
    rows = _events_between(data, who, start, end)
    if len(day_cues) == 1:
        rows = [e for e in rows if e.get("date") == day_cues[0].isoformat()]
        start = end = day_cues[0]
    hits = [e for e in rows if all(any(_word_match(w, s) for s in re.findall(r"\w{3,}", _fold(e.get("title", "")))) for w in words)]
    if not hits and len(words) >= 2:  # "Florian Krüger" against the title "Kontrolle Krüger": no title has every word; the most specific single word that matches is shown, and it is said that only this word fits
        by_word = {w: [e for e in rows if any(_word_match(w, s) for s in re.findall(r"\w{3,}", _fold(e.get("title", ""))))] for w in words}
        found = {w: h for w, h in by_word.items() if h}
        if found:
            w = min(found, key=lambda k: len(found[k]))
            part = sorted(found[w], key=lambda e: (e["date"], e["start"]))[:5]
            lines = [f"{dt.date.fromisoformat(e['date']).strftime('%d.%m.%Y')} {e['start']} Uhr: {e['title']}" for e in part]
            shown = {_fold(x): x for x in re.findall(r"\w{3,}", query or "")}  # the person's own spelling, not the folded one
            return ToolResult(text_de=f"Keinen Termin mit allen Wörtern „{' '.join(shown.get(x, x) for x in words)}“ gefunden; nur „{shown.get(w, w)}“ passt:\n" + "\n".join(lines), facts=lines, sources=[f"Kalender {e['date']}, Termin {e['id']}" for e in part], data={"events": [e["id"] for e in part], "partial_word": w})
    if not hits and len(day_cues) == 1:
        return ToolResult(ok=False, abstain=f"Einen Termin mit „{' '.join(words)}“ finde ich am {day_cues[0].strftime('%d.%m.%Y')} nicht.", data={"events": []})
    if not hits:
        return ToolResult(ok=False, abstain=f"Einen Termin mit „{query}“ finde ich vom {start.strftime('%d.%m.%Y')} bis {end.strftime('%d.%m.%Y')} nicht.", data={"events": []})
    hits.sort(key=lambda e: (e["date"], e["start"]))
    lines = [f"{dt.date.fromisoformat(e['date']).strftime('%d.%m.%Y')} {e['start']} Uhr: {e['title']}" for e in hits[:5]]
    return ToolResult(text_de="Gefundene Termine:\n" + "\n".join(lines), facts=lines, sources=[f"Kalender {e['date']}, Termin {e['id']}" for e in hits[:5]], data={"events": [e["id"] for e in hits[:5]], "date": hits[0]["date"]})  # "date": the day of the first hit, for a later step that asks about that day


_FIND_STOP = {"wann", "termin", "termine", "meeting", "meetings", "call", "calls", "appointment", "appointments", "mein", "meine", "meinen", "dem", "der", "die", "das", "den", "mit", "ist", "hab", "habe", "noch", "nochmal", "eigentlich", "was", "bei", "und", "von", "zum", "zur", "wie"}


def _events_between(data, who, start: dt.date, end: dt.date) -> list[dict]:
    if hasattr(data, "calendar_range"):
        return list(data.calendar_range(who, start, end))
    rows, d = [], start
    while d <= end:
        rows.extend(data.calendar(who, d))
        d += dt.timedelta(days=1)
    return rows


def tasks_overdue(who: Identity, data: PartnerData, today: dt.date, **_) -> ToolResult:
    rows = [t for t in data.tasks(who) if not t.get("done") and t.get("due") and str(t["due"]) < today.isoformat()]  # a task without a deadline is never overdue (the partner data may have none)
    rows.sort(key=lambda t: (str(t["due"]), str(t.get("id", ""))))
    if not rows:
        return ToolResult(text_de="Es sind keine Aufgaben überfällig.", sources=["Aufgabenliste"], data={"tasks": []})
    lines = [f"{t['title']} (fällig am {dt.date.fromisoformat(t['due']).strftime('%d.%m.%Y')})" for t in rows]
    return ToolResult(text_de=f"{len(rows)} überfällige Aufgabe{'n' if len(rows) != 1 else ''}:\n" + "\n".join(lines), facts=lines, sources=[f"Aufgabe {t['id']}" for t in rows],
                      data={"tasks": [t["id"] for t in rows]})


def tasks_find(who: Identity, data: PartnerData, today: dt.date, query: str | None = None, **_) -> ToolResult:
    """"Ist die Aufgabe mit dem Angebot Kraus überfällig?": the tasks of the person whose title contains every word of the query, each with its real state (open, overdue, not yet due, without deadline, done)."""
    words = [_fold(w) for w in re.findall(r"\w{3,}", (query or "").lower()) if _fold(w) not in _FIND_STOP | {"aufgabe", "aufgaben", "überfällig", "ueberfaellig"}]
    if not words:
        return ToolResult(ok=False, abstain="Welche Aufgabe meinen Sie? Bitte nennen Sie ein Stichwort oder einen Namen aus der Aufgabe.")
    hits = [r for r in data.tasks(who) if all(any(_word_match(w, x) for x in re.findall(r"\w{3,}", _fold(r.get("title", "")))) for w in words)]
    if not hits:
        return ToolResult(ok=False, abstain=f"Eine Aufgabe mit „{query}“ finde ich nicht.", data={"tasks": []})
    hits.sort(key=lambda r: (str(r.get("due") or "9999"), str(r.get("id", ""))))
    lines = []
    for r in hits[:5]:
        if r.get("done"):
            state = "erledigt"
        elif not r.get("due"):
            state = "offen, ohne Frist"
        elif str(r["due"]) < today.isoformat():
            state = f"überfällig (Frist {dt.date.fromisoformat(r['due']).strftime('%d.%m.%Y')})"
        else:
            state = f"offen, noch nicht überfällig (Frist {dt.date.fromisoformat(r['due']).strftime('%d.%m.%Y')})"
        lines.append(f"{r['title']}: {state}")
    return ToolResult(text_de="Gefundene Aufgaben:\n" + "\n".join(lines), facts=lines, sources=[f"Aufgabe {r['id']}" for r in hits[:5]], data={"tasks": [r["id"] for r in hits[:5]]})


_STATUS_Q = re.compile(r"(?i)\bwie\s+(?:steht(?:'s|\s+es)?|läuft(?:'s|\s+es)?)\s+(?:es\s+)?um\s+(.+?)\s*(?:[?!.]|$)|\b(?:wie|was)\s+ist\s+der\s+(?:stand|status)\s+(?:von|bei|der|des|vom)\s+(.+?)\s*(?:[?!.]|$)")


def status_question_query(utterance: str) -> str | None:
    """"Wie steht es um Lieferung für Okonkwo?" / "Wie ist der Stand von Mahnung Weber?": the words the state of ONE thing is asked about, or None. The caller only uses it when a task carries all those words."""
    m = _STATUS_Q.search(utterance)
    q = (m.group(1) or m.group(2)) if m else None
    q = re.sub(r"(?i)^(?:die|der|das|den|dem|unsere?n?|meine?n?)\s+", "", q or "").strip()
    return q if q and len(q.split()) <= 6 else None


def extra_task_words(utterance: str, query: str | None) -> list[str]:
    """Capitalised words of the sentence that the model's task query left out ("Ist die Aufgabe mit Wolf und dem Mahnung schon überfällig?" with query "Wolf": Mahnung). No sentence opener, no stop word."""
    have = {_fold(w) for w in re.findall(r"\w{3,}", (query or "").lower())}
    out = []
    for i, m in enumerate(re.finditer(r"[A-ZÄÖÜ][\wäöüß-]{2,}", utterance)):
        w = m.group(0)
        at_start = not utterance[:m.start()].strip() or utterance[:m.start()].rstrip().endswith((".", "!", "?"))
        if at_start or _fold(w) in _FIND_STOP | {"aufgabe", "aufgaben", "überfällig", "ueberfaellig", "guten", "morgen", "danke", "bitte"} or _fold(w) in have or w.lower() in _NOT_A_NAME:
            continue
        out.append(w)
    return out


def period_range(period: str | None, today: dt.date) -> tuple[dt.date, dt.date, str] | None:
    p = (period or "").strip().lower()
    if p in ("woche", "diese woche"):
        start = today - dt.timedelta(days=today.weekday())
        return start, start + dt.timedelta(days=6), "in dieser Woche"
    if p in ("monat", "diesen monat", "dieser monat"):
        start = today.replace(day=1)
        nxt = (start + dt.timedelta(days=32)).replace(day=1)
        return start, nxt - dt.timedelta(days=1), "in diesem Monat"
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})", p)
    if m:
        a, b = dt.date.fromisoformat(m.group(1)), dt.date.fromisoformat(m.group(2))
        return (a, b, f"vom {a.strftime('%d.%m.%Y')} bis {b.strftime('%d.%m.%Y')}") if a <= b else None
    if re.search(r"\bwoche\b", p) and not re.search(r"letzt|vorig|vergangen|n[aä]chst|kommend|vor\s", p):  # "woche gesamt": the week that is running; the model writes the word in many forms
        return period_range("woche", today)
    if re.search(r"\bmonat\b", p) and not re.search(r"letzt|vorig|vergangen|n[aä]chst|kommend|vor\s", p):
        return period_range("monat", today)
    found = periods_in(p, today)  # the model wrote the period in words ("letzte Woche", "November") because the person's own words were misspelled: read them like any other words
    return found[0] if found else None


_MONTH = A.MONAT_NR
_MONTH_NAMES = {1: "Januar", 2: "Februar", 3: "März", 4: "April", 5: "Mai", 6: "Juni", 7: "Juli", 8: "August", 9: "September", 10: "Oktober", 11: "November", 12: "Dezember"}
_UNITS = {"ein": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9}
_ORD_BASE = ["erste", "zweite", "dritte", "vierte", "fünfte", "sechste", "siebte", "achte", "neunte", "zehnte", "elfte", "zwölfte", "dreizehnte", "vierzehnte", "fünfzehnte", "sechzehnte", "siebzehnte", "achtzehnte", "neunzehnte", "zwanzigste"]
_ORD_DAY = {w: i + 1 for i, w in enumerate(_ORD_BASE)} | {f"{u}undzwanzigste": 20 + n for u, n in _UNITS.items()} | {"dreißigste": 30, "dreissigste": 30, "einunddreißigste": 31, "einunddreissigste": 31}
_ORD_RX = "(?:" + "|".join(sorted(_ORD_DAY, key=len, reverse=True)) + r")[nrsm]?"


def ordinal_day(word: str) -> int | None:
    """"zweiundzwanzigsten" -> 22 (a spoken day of the month)."""
    w = word.lower()
    return _ORD_DAY.get(w) or _ORD_DAY.get(w[:-1])


_MONTH_RX = A.MONAT_RX
_END = rf"(?:heute|gestern|vorgestern|(?:\d{{1,2}}\.|{_ORD_RX})(?:\s?(?:\d{{1,2}}\.?|{_MONTH_RX}))?(?:\s?\d{{4}})?)"
_RANGE = re.compile(rf"\b(?:vom|von|ab(?:\s+dem)?|zwischen(?:\s+dem)?)\s+(?P<a>{_END})\s+(?:bis(?:\s+(?:zum|[a-zäöüß]{{6,}}\.?|inkl\.))?|und)\s+(?P<b>{_END})", re.I)


def _end_date(token: str, today: dt.date, month_year: tuple[int, int] | None) -> dt.date | None:
    s = token.strip().lower()
    if s in ("heute", "gestern", "vorgestern"):
        return today + dt.timedelta(days={"heute": 0, "gestern": -1, "vorgestern": -2}[s])
    m = re.fullmatch(rf"(\d{{1,2}}|{_ORD_RX})\.?\s?(?:(\d{{1,2}})\.?|({_MONTH_RX}))?(?:\s?(\d{{4}}))?", s)
    if not m:
        return None
    day = int(m.group(1)) if m.group(1).isdigit() else ordinal_day(m.group(1))
    month = int(m.group(2)) if m.group(2) else _MONTH.get((m.group(3) or "").lower())
    year = int(m.group(4)) if m.group(4) else None
    if month is None and month_year:
        month, year = month_year[0], year or month_year[1]
    if not day or not month:
        return None
    try:
        return dt.date(year or today.year, month, day)
    except ValueError:
        return None


def _month_typos_fixed(text: str) -> str:
    """A misspelt month name ("Otkober", "Oktber") is that month: words of six letters or more that are a close match of exactly one month name get the correct spelling before the period is read."""
    import difflib

    names = [m for m in _MONTH if len(m) >= 5]
    def fix(m: re.Match) -> str:
        w = m.group(0)
        if w.lower() in _MONTH or len(w) < 5:
            return w
        hit = difflib.get_close_matches(w.lower(), names, n=2, cutoff=0.82)
        return hit[0].capitalize() if len(hit) == 1 or (len(hit) == 2 and _MONTH[hit[0]] == _MONTH[hit[1]]) else w
    return re.sub(r"[A-Za-zÄÖÜäöüß]{5,}", fix, text)


def periods_in(text: str, today: dt.date) -> list[tuple[dt.date, dt.date, str]]:
    """The periods the WORDS of the person name (this/last week, this/last month, a month name, "vom 1. bis 4. Dezember", "vom 25.11. bis heute"), in the order of the text. The code reads them;
    the model's own period is only a fallback. Each match is cut out of the text so that a month inside a range is not read a second time."""
    out: list[tuple[int, dt.date, dt.date, str]] = []
    text = _month_typos_fixed(text)
    rest = text
    for m in re.finditer(r"\b(?:letzte[rnms]?|vergangene[rnms]?|vorige[rnms]?)\s+(?:und|plus|sowie|\+)\s+(?:diese[rnms]?|aktuelle[rnms]?)\s+woche\b", text, re.I):  # "letzte plus diese Woche": one period
        mon = today - dt.timedelta(days=today.weekday())
        out.append((m.start(), mon - dt.timedelta(days=7), mon + dt.timedelta(days=6), "in der letzten und dieser Woche"))
        rest = rest.replace(m.group(0), " " * len(m.group(0)), 1)
    for m in _RANGE.finditer(text):
        b_month = re.search(rf"(\d{{1,2}})\.\s?(\d{{1,2}})\.?|({_MONTH_RX})", m.group("b"), re.I)
        month_year = None
        if b_month:
            mon = int(b_month.group(2)) if b_month.group(2) else _MONTH[b_month.group(3).lower()]
            ymatch = re.search(r"\d{4}", m.group("b"))
            month_year = (mon, int(ymatch.group(0)) if ymatch else today.year)
        b = _end_date(m.group("b"), today, None)
        a = _end_date(m.group("a"), today, month_year)
        if a and b and a > b and a.year == b.year and not re.search(r"\d{4}", m.group("a")):
            a = a.replace(year=a.year - 1)
        if a and b and a <= b:
            out.append((m.start(), a, b, f"vom {a.strftime('%d.%m.%Y')} bis {b.strftime('%d.%m.%Y')}"))
            rest = rest.replace(m.group(0), " " * len(m.group(0)), 1)
    monday = today - dt.timedelta(days=today.weekday())
    first = today.replace(day=1)
    prev_last = first - dt.timedelta(days=1)
    simple = [
        (re.compile(r"\b(?:letzte[rnms]?|vergangene[rnms]?|vorige[rnms]?)\s+woche\b|\bvorwoche\b", re.I), (monday - dt.timedelta(days=7), monday - dt.timedelta(days=1), "in der letzten Woche")),
        (re.compile(r"\b(?:diese[rnms]?|aktuelle[rnms]?|laufende[rnms]?)\s+woche\b", re.I), (monday, monday + dt.timedelta(days=6), "in dieser Woche")),
        (re.compile(r"\b(?:letzte[rnms]?|vergangene[rnms]?|vorige[rnms]?)\s+monat\b|\bvormonat\b", re.I), (prev_last.replace(day=1), prev_last, "im letzten Monat")),
        (re.compile(r"\b(?:diese[rnms]?|aktuelle[rnms]?|laufende[rnms]?)\s+monat\b", re.I), (first, (first + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1), "in diesem Monat")),
    ]
    for rx, (a, b, label) in simple:
        for m in rx.finditer(rest):
            out.append((m.start(), a, b, label))
            rest = rest[: m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
    for m in re.finditer(r"\b(heute|gestern)\b", rest, re.I):  # a single day
        day = today - dt.timedelta(days=1 if m.group(1).lower() == "gestern" else 0)
        out.append((m.start(), day, day, f"am {day.strftime('%d.%m.%Y')}"))
    for m in re.finditer(rf"\b({_MONTH_RX})(?:stunden|zeiten|arbeitszeit\w*)?(?:\s+(\d{{4}}))?\b", rest, re.I):  # "Novemberstunden" names the month too
        mon = _MONTH[m.group(1).lower()]
        year = int(m.group(2)) if m.group(2) else (today.year if mon <= today.month else today.year - 1)  # a month name without a year is the latest one that is not in the future
        a = dt.date(year, mon, 1)
        b = (a + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
        out.append((m.start(), a, b, f"im {_MONTH_NAMES[mon]} {year}"))
    out.sort(key=lambda x: x[0])
    seen, res = set(), []
    for _, a, b, label in out:
        if (a, b) not in seen:
            seen.add((a, b))
            res.append((a, b, label))
    return res


def time_sum(who: Identity, data: PartnerData, today: dt.date, period: str | None = None, **_) -> ToolResult:
    rng = period_range(period, today)
    if rng is None:
        return ToolResult(ok=False, abstain="Den Zeitraum kann ich nicht eindeutig bestimmen (Woche, Monat oder von..bis).")
    start, end, label = rng
    rows = data.time_entries(who, start, end)
    total = sum((Decimal(str(r["hours"])) for r in rows if r.get("hours") is not None), Decimal(0))
    return ToolResult(text_de=f"Gearbeitet {label}: {de_number(total, 'Stunden')} ({len(rows)} Einträge, {start.strftime('%d.%m.%Y')} bis {end.strftime('%d.%m.%Y')}).",
                      sources=[f"Zeiteintrag {r['id']}" for r in rows], data={"hours": str(total), "entries": len(rows)})


def mail_summary(who: Identity, data: PartnerData, today: dt.date, mail_id: str | None = None, **_) -> ToolResult:
    m = data.mail(who, mail_id or "")
    if not m:
        return ToolResult(ok=False, abstain="Diese E-Mail finde ich nicht oder darf sie nicht öffnen.")
    if not str(m.get("body") or "").strip():  # nothing to summarise or answer: said plainly, nothing written
        return ToolResult(ok=False, abstain=f"Die E-Mail „{m['subject'] or '(ohne Betreff)'}“ von {m['from']} enthält keinen Text. Wenn der Inhalt in einem Anhang steht, kann ich ihn nicht lesen.")
    return ToolResult(needs_llm=True, facts=[m["subject"], m["body"]], sources=[f"E-Mail {m['id']} von {m['from']}"], allowed_text=m["subject"] + "\n" + m["body"],
                      data={"kind": "summary", "mail": m["id"], "from": m["from"], "subject": m["subject"], "body": m["body"]})


def mail_draft(who: Identity, data: PartnerData, today: dt.date, mail_id: str | None = None, **_) -> ToolResult:
    r = mail_summary(who, data, today, mail_id)
    if r.ok:
        r.data["kind"] = "draft"
        r.proposed_action = None  # a draft lands in the reply window; sending is a separate confirmed action
    return r


def _fold(s: str) -> str:
    """Lower case, umlauts and sharp s written out: 'Kündigung', 'kuendigung' and 'KUNDIGUNG' find the same passage."""
    return s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")



_ENDINGS = ("ern", "en", "er", "es", "em", "e", "n", "s")


def _ending_stem(w: str) -> str:
    for suf in _ENDINGS:
        if w.endswith(suf) and len(w) - len(suf) >= 5:
            return w[:-len(suf)]
    return w


def _word_match(q: str, s: str) -> bool:
    """One query word against one word of the text (both folded): the same word in another inflection ("Urlaubsanträge" / "Urlaubsantrag": the stems agree), the stem as the beginning of a compound
    ("Fluchtwege" / "Fluchtwegpläne"), or a compound that contains the other as its head or tail ("Zahlungsbedingungen" / "Zahlung", "Monatsrate" / "Rate"). Two words that differ INSIDE ("Brandl" / "Brandt")
    are two names, not two forms of one word."""
    if len(q) < 4 or len(s) < 4:
        return False
    if q == s:
        return True
    sq, ss = _ending_stem(q), _ending_stem(s)
    short, long = (sq, ss) if len(sq) <= len(ss) else (ss, sq)
    if len(short) >= 5 and long.startswith(short):
        return True
    shorter, longer = (q, s) if len(q) <= len(s) else (s, q)
    return len(shorter) >= 6 and longer.startswith(shorter) or len(shorter) >= 4 and longer.endswith(shorter) and len(longer) - len(shorter) >= 3


_QUESTION_STOP = {"wie", "was", "wer", "wo", "wann", "welche", "welcher", "welches", "welchen", "ist", "sind", "wird", "werden", "hat", "haben", "habe", "gibt", "steht", "stehen", "kann", "kannst", "bitte", "mir", "mal", "auch", "noch", "dann", "dazu",
                  "und", "oder", "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "mit", "von", "vom", "zum", "zur", "aus", "auf", "bei", "für", "fuer", "ueber", "über", "laut", "hoch", "lang", "viel", "viele", "sagt", "sag", "nenne", "zeige", "zeig", "dokument", "datei", "brief", "kurz", "zusammen", "fass", "fasse", "zusammenfassung", "zusammenfassen", "drum", "kümmert", "kuemmert", "wissen", "sagen", "meinen",
                  "soll", "sollen", "sollte", "sollten", "sein", "muss", "muessen", "müssen", "wurde", "wurden", "zeit", "lange", "langer", "langen"}  # auxiliary and modal verbs name no subject ("Wann soll der Baubeginn sein?": the subject is the start of the works)


def content_words(utterance: str) -> list[str]:
    """The words of a question that name its subject (no question words, articles or politeness), folded; the words a passage of a document has to carry."""
    out = []
    for w in re.findall(r"\w{4,}", utterance):
        f = _fold(w)
        if f not in _QUESTION_STOP and _fold(w.lower()) not in _QUESTION_STOP and f not in out:
            out.append(f)
    return out


_ARITH_WORDS = re.compile(r"(?i)\b(?:prozent|brutto|netto|mehrwertsteuer|mwst|umsatzsteuer|rabatt|skonto|aufschlag|summe|differenz|gesamt\w*|zusammen|günstig\w*|teuer\w*|durchschnitt\w*|pro\s+monat|jahr\w*|insgesamt|rechne\w*|wie\s+viel\w*)\b|%")


def numbers_in_text(text: str) -> set[Decimal]:
    return set(Z.zahlen(text))  # German, Austrian and Swiss notation (vyvy_core/zahlformat.py, separators from CLDR via Babel)


def arith_intent(utterance: str) -> bool:
    """A calculation the request itself carries: at least two numbers and a word of calculating (percent, net, gross, discount, total ...)."""
    return len(numbers_in_text(utterance)) >= 2 and bool(_ARITH_WORDS.search(utterance))


def _teile(a: Decimal, b: Decimal) -> Decimal:
    if b == 0:
        raise ValueError("Division durch null")
    return a / b


def _funktion(f):
    def rufe(*werte: Decimal) -> Decimal:
        if not werte:
            raise ValueError("nicht erlaubter Ausdruck")
        return f(list(werte))

    return rufe


class _Rechner(SimpleEval):
    """simpleeval mit fester Whitelist, kein eigener Baumläufer: erlaubt sind Zahlen, + - * / und das Minus vor einem Wert, Klammern, die Namen früherer Schritte und die Funktionen
    durchschnitt, summe, min und max. Alles andere (Attribute, Indizes, Vergleiche, Texte, Wahrheitswerte, Aufrufe mit Namen=Wert) ist kein Knoten dieses Rechners. Jede Zahl wird zu Decimal, und
    bei `strict` muss sie in der Anfrage stehen (oder eine Prozentmechanik davon sein)."""

    def __init__(self, bekannt: dict, ok: set, strict: bool, funktionen: dict | None = None) -> None:
        super().__init__(operators={ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: _teile, ast.USub: operator.neg},
                         functions={"_mittel": _funktion(lambda w: sum(w, Decimal(0)) / len(w)), "_summe": _funktion(lambda w: sum(w, Decimal(0))), "_min": _funktion(min), "_max": _funktion(max), **(funktionen or {})},
                         names=dict(bekannt))
        self.nodes = {k: v for k, v in self.nodes.items() if k in (ast.Name, ast.UnaryOp, ast.BinOp, ast.Call, ast.Constant)}
        self.ok, self.ok_normal, self.strict = ok, {x.normalize() for x in ok}, strict

    def _eval_constant(self, node):
        if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
            raise ValueError("nicht erlaubter Ausdruck")
        d = Decimal(str(node.value))
        if self.strict and d not in self.ok and d.normalize() not in self.ok_normal:
            raise ValueError(f"Zahl {d} steht nicht in der Anfrage")
        return d


def rechne_direkt(text: str, namen: dict[str, Decimal], funktionen: dict | None = None) -> Decimal:
    """Ein Ausdruck in Programmschreibweise (Punkt als Dezimalzeichen, wie ihn eine Tabellenformel trägt) mit denselben Grenzen wie safe_eval, aber ohne die Lesehilfe für Modelltext und ohne die Pflicht,
    dass jede Zahl in einer Anfrage steht: für Werte, die das Programm selbst aus einer Datei liest. `funktionen` nennt weitere erlaubte Aufrufe (Name in Kleinbuchstaben mit Unterstrich davor)."""
    try:
        baum = ast.parse(text, mode="eval")
        wert = _Rechner(namen, set(), False, funktionen).eval(text, previously_parsed=baum.body)
    except SyntaxError:
        raise ValueError("Ausdruck nicht lesbar") from None
    except (InvalidExpression, TypeError, KeyError):
        raise ValueError("nicht erlaubter Ausdruck") from None
    if not isinstance(wert, Decimal):
        raise ValueError("nicht erlaubter Ausdruck")
    return wert


def safe_eval(expr: str, known: dict[str, Decimal], allowed: set[Decimal], strict: bool = True) -> Decimal:
    """Exact arithmetic on an expression the model wrote: only numbers, + - * / and brackets and the names of earlier steps. Every number must stand in the request (or be a percent mechanic: 1, 100, 1 + p/100, p/100
    of a number of the request); anything else is refused with ValueError, never evaluated. The evaluation is simpleeval with a fixed whitelist (`_Rechner`); `_ausdruck` only makes the text readable."""
    ok = set(allowed) | {Decimal(i) for i in (*range(1, 13), 24, 60, 100, 1000)} | {Decimal(1) + p / 100 for p in allowed} | {p / 100 for p in allowed}
    text = _ausdruck(expr, ok, known)
    if not re.search(r"[\w(]", text):
        raise ValueError("kein Ausdruck")
    try:
        baum = ast.parse(text, mode="eval")
    except SyntaxError:
        raise ValueError("Ausdruck nicht lesbar") from None
    try:
        wert = _Rechner(known, ok, strict).eval(text, previously_parsed=baum.body)
    except (InvalidExpression, TypeError, KeyError):
        raise ValueError("nicht erlaubter Ausdruck") from None
    if not isinstance(wert, Decimal):
        raise ValueError("nicht erlaubter Ausdruck")
    return wert


_FUNKTIONEN = {"_mittel", "_summe", "_min", "_max"}
_FUNKTIONSWORTE = (("durchschnitt|mittelwert|mittel|schnitt|average|avg|mean", "_mittel"), ("summe|sum", "_summe"), ("minimum|min", "_min"), ("maximum|max", "_max"))


def _ausdruck(expr: str, ok: set[Decimal], known: dict) -> str:
    """The expression as the model writes it, made readable without changing a number (suite 49875969276: 27 failed calls on "1.250", "2.340,00", "12 x 4,50 Euro", "= 54"):
    German thousands and decimals by what the request allows ("1.250" is 1250 when the request says 1.250), units and words that are no step name are dropped, × x · ÷ − as operators,
    a result written after "=" is ignored. Every number still has to stand in the request or come from a step."""
    e = expr.split("=")[0] if "=" in expr and not re.search(r"[<>!]=|==", expr) else expr
    e = e.replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-").replace("–", "-")
    e = re.sub(r"(?<=\d)\s*[xX]\s*(?=\d)", "*", e)
    e = re.sub(r"(\d+(?:[.,]\d+)*)\s*%", r"(\1/100)", e)

    def zahl(m: re.Match) -> str:
        t = m.group(0)
        deutsch = t.replace(".", "").replace(",", ".") if ("," in t or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t)) else t
        if deutsch != t and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t) and Decimal(t) in ok and Decimal(deutsch) not in ok:
            return t  # "1.19" in Python notation that the request allows as such
        return deutsch

    for wort, f in _FUNKTIONSWORTE:
        e = re.sub(rf"(?i)\b(?:{wort})\s*\(", f + "(", e)
    e = re.sub(r"(?<=\d),\s+(?=\d)", " , ", e)  # "1.250, 980": a list separator, not a decimal comma
    e = re.sub(r"\d+(?:[.,]\d+)+", zahl, e)
    einheit = r"(?:[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß]*|€)"
    e = re.sub(rf"(?<=[A-Za-zÄÖÜäöüß€])\s*/\s*{einheit}", " ", e)  # a unit of a rate ("kg/Karton", "€/km", "Kartons/Palette") is no division (suite: "2,5 kg/Karton * 48 Kartons/Palette * 12" became 2,5 / 48 / 12)
    namen = [m.group(0) for m in re.finditer(r"[A-Za-zÄÖÜäöüß_][\wÄÖÜäöüß]*", e) if m.group(0) not in known and m.group(0) not in _FUNKTIONEN]
    e = re.sub(r"[A-Za-zÄÖÜäöüß_][\wÄÖÜäöüß]*", lambda m: m.group(0) if m.group(0) in known or m.group(0) in _FUNKTIONEN else " ", e)  # "Euro", "km", "Stück": units, no names
    e = e.replace("€", " ")
    vorher = re.sub(r"\s+", "", e)
    for _ in range(4):  # a removed word leaves operators behind
        e = re.sub(r"([-+*/])\s*[*/]+", r"\1", e)
        e = re.sub(r"[-+*/]\s*(?=\)|$)", "", e.strip())
        e = re.sub(r"(?:(?<=\()|^)\s*[*/]", "", e)
        e = re.sub(r"\(\s*\)", "", e)
    if re.sub(r"\s+", "", e) != vorher:  # a word stood where a number belongs ("gesamtgewicht_kg / 1000" became 1000): never guess the missing operand
        raise ValueError(f"unbekannter Name im Ausdruck ({', '.join(namen[:3]) or 'Wort'}): nutze Zahlen der Anfrage oder Namen früherer Rechnungen")
    return re.sub(r"\s+", " ", e).strip()


def register_violation(text: str, utterance: str) -> str:
    """The form of address the person asked for ("Anrede mit Du", "per Sie"; without a word: Sie) against the text: "du" with "Sehr geehrte" or "Sie" in the same letter is wrong German. Returns what is wrong ("" = fine)."""
    text = re.sub(r"\[[^\]]*\]", "", text)  # an empty field ("[Ihr Name]") is no form of address
    du = re.search(r"(?i)\b(?:mit\s+du|per\s+du|duz\w*|du-?form|anrede\s+du|auf\s+du)\b", utterance)  # "duze mich", "duz mich" too (kontrast pair 08A, 18.12.2026)
    if du:
        return "Anrede mit Du verlangt, im Text stehen aber Sie-Formen" if re.search(r"\bSie\b|\bIhr(?:e|en|em|er)?\b|Sehr geehrte|Mit freundlichen Gr", text) else ""
    return "Anrede mit Sie verlangt, im Text stehen aber Du-Formen" if re.search(r"(?i)\b(?:du|dir|dich|dein\w*)\b", text) else ""


def action_template(utterance: str, docs: dict[str, str] | None = None) -> str:
    """A template for what the assistant does not carry out itself (send a mail, enter an appointment, transfer money): text with empty fields in square brackets that the person completes and sends or enters
    on their own. Deterministic, no model: nothing is invented, no figure is filled in. A document the request names is listed as the attachment. Returns "" when no template fits (a web search)."""
    low = utterance.lower()
    attach = [t.split(":")[0] for t in (docs or {}).values() if title_words_named(utterance, t)]
    attach = list(dict.fromkeys(attach))[:2]
    if re.search(r"überweis|ueberweis|bezahl|\bzahl", low):
        return "Empfänger: [Name]\nIBAN: [IBAN]\nBetrag: [Betrag in Euro]\nVerwendungszweck: [Rechnungs- oder Auftragsnummer]\nAusführung am: [Datum]"
    if re.search(r"excel|tabelle|xlsx|csv", low):
        return "Position;Menge;Einzelpreis (netto);Summe (netto)\n[Position];[Menge];[Preis];=Menge*Preis\n\nSumme netto: =SUMME(Summe-Spalte)\nUmsatzsteuer [Satz in Prozent]: =Summe netto*Satz\nSumme brutto: =Summe netto+Umsatzsteuer\n\n(In Excel oder Numbers einfügen: Text → Spalten, Trennzeichen Semikolon.)"
    if re.search(r"präsentation|praesentation|folie|powerpoint|slides", low):
        return "Folie 1 – Titel: [Thema], [Name], [Datum]\nFolie 2 – Ausgangslage: [drei Stichpunkte]\nFolie 3 – Lösung: [Kernaussage, zwei Belege]\nFolie 4 – Zahlen: [Tabelle oder Diagramm mit Quelle]\nFolie 5 – Nächste Schritte: [Aufgabe, Verantwortliche(r), Frist]"
    if re.search(r"aufgabe|to-?do|erinner|wiedervorlage|frist", low) and not re.search(r"termin", low):
        return "Aufgabe: [Was ist zu tun]\nFällig am: [TT.MM.JJJJ]\nZuständig: [Name]\nPriorität: [hoch / mittel / niedrig]\nNotiz: [Hinweise]"
    if re.search(r"termin|kalender|eintrag|trag\w*\s+(?:ein|mir)", low):
        return "Termin: [Titel]\nDatum: [TT.MM.JJJJ]\nUhrzeit: [von – bis]\nOrt: [Ort]\nTeilnehmer: [Namen]\nNotiz: [Hinweise]"
    if re.search(r"mail|nachricht|schick|send|schreib|brief|antwort", low):
        return ("Betreff: [Betreff]\n\nSehr geehrte(r) [Name],\n\n[Anlass in einem Satz]. [Angaben, die der Empfänger braucht]\n\nBei Fragen melde ich mich gern.\n\nMit freundlichen Grüßen\n[Ihr Name]"
                + (("\n\nAnhang: " + "; ".join(attach)) if attach else ""))
    return ""


def split_sentences(page: str) -> list[str]:
    """The sentences of one page. A PDF breaks lines inside a sentence ("Die ordentliche Kündigungsfrist" / "beträgt 4 Wochen."): a line without a closing mark that is continued by a lower-case word (or ends in a comma)
    belongs to the next line (a full-width line, a comma or a lower-case start); a heading, a numbered clause, a list item and a table row stay alone."""
    merged: list[str] = []
    for line in (x.strip() for x in page.split("\n")):
        if line and merged and merged[-1] and not re.search(r"[.!?:;]$", merged[-1]) and not re.match(r"(?:\d+(?:\.\d+)*\.?\s|[•\-–]\s)", line) and (re.match(r"[a-zäöüß]", line) or merged[-1].endswith(",") or len(merged[-1]) >= 60):
            merged[-1] += " " + line
        else:
            merged.append(line)
    return [x for m in merged for x in re.split(r"(?<=[.!?])\s+", m) if x.strip()]


_AMOUNT_TAILS = ("betrag", "summe", "preis", "kosten")


def _heads(word: str) -> list[str]:
    """A word of the question and, for an amount compound, its head: "Nettobetrag" is "netto" in a quotation ("Summe netto 12.480,50 €")."""
    return [word] + [word[:-len(t)] for t in _AMOUNT_TAILS if word.endswith(t) and len(word) - len(t) >= 4]


def title_words_named(utterance: str, title: str) -> int:
    """How many words of the question are in the title of a document (file name and first line): "im Angebot Badsanierung" names the file "Angebot Badsanierung 2026-117.pdf" even when the model's search words
    were only "Bruttobetrag"."""
    tw = re.findall(r"\w{4,}", _fold(title))
    return sum(1 for w in content_words(utterance) if any(_strong_match(w, y) for y in tw))


def _strong_match(q: str, s: str) -> bool:
    """A word of the question against a word of a passage for the SEARCH ACROSS documents: the same word in another inflection, or a compound that ends in the other word; a shared beginning of only five letters
    ("Monatsmiete" / "Monaten") is no match (the looser rule of `_word_match` is for a search inside one chosen document)."""
    if q == s:
        return True
    if min(len(q), len(s)) < 5:
        return False
    if (min(len(q), len(s)) >= 5 and (q.endswith(s) or s.endswith(q))) and _word_match(q, s):
        return True
    if not _word_match(q, s) and min(len(q), len(s)) < 7:
        return False
    import difflib

    m = difflib.SequenceMatcher(None, _ending_stem(q), _ending_stem(s)).find_longest_match(0, len(_ending_stem(q)), 0, len(_ending_stem(s)))
    return m.size >= 6  # a shared stretch of six letters ("geliefert" / "Lieferung": liefer), not five ("Monatsmiete" / "Monaten": monat)


def search_documents(who: Identity, data: PartnerData, docs: dict[str, str], utterance: str, limit: int = 6) -> list[dict]:
    """Passages of ALL documents the person can open that carry words of the question: sentence, page, document, and how many distinct question words the sentence (or the title of its document) has. No document has to be
    chosen first; a question that names no file is the normal case. Ranked by matched words, then by document order."""
    words = content_words(utterance)
    if not words:
        return []
    sents = []
    for order, (doc_id, title) in enumerate(docs.items()):
        pages = data.document_pages(who, doc_id)
        for n, page in enumerate(pages or [], 1):
            for sent in split_sentences(page):
                if sent.strip():
                    sents.append((doc_id, title, n, " ".join(sent.split()), re.findall(r"\w{4,}", _fold(sent)), re.findall(r"\w{4,}", _fold(title)), order))
    carries = lambda w, sw: any(_strong_match(v, y) for v in _heads(w) for y in sw)  # noqa: E731
    df = {w: sum(1 for x in sents if carries(w, x[4])) for w in words}  # how many sentences carry the word: a word of every sentence ("Vertrag") says little, a rare one ("Kündigungsfrist") a lot
    weight = {w: 1.0 / (1 + df[w]) for w in words}
    found = []
    wants_figure = bool(re.search(r"(?i)\bwie\s+(?:lang\w*|hoch|viel\w*|oft|gro(?:ß|ss)\w*|teuer|alt)\b|\bwann\b", utterance))  # the question asks for a duration, an amount or a date: a passage with a figure is the better one among equals
    for doc_id, title, n, sent, sw, tw, order in sents:
        matched = [w for w in words if carries(w, sw)]
        title_hit = [w for w in words if w not in matched and carries(w, tw)]
        if matched:
            found.append({"doc_id": doc_id, "title": title, "page": n, "sentence": sent, "matched": len(matched), "title_matched": len(title_hit), "words": matched + title_hit, "order": order, "score": sum(weight[w] for w in matched) + 0.5 * sum(weight[w] for w in title_hit) + (0.02 if wants_figure and re.search(r"\d|(?i:\b(?:zwei|drei|vier|f\u00fcnf|sechs|sieben|acht|neun|zehn|elf|zw\u00f6lf|hundert|tausend)\w*)", sent) else 0.0)})
    carried = {h["doc_id"] for h in found}
    for doc_id, title in docs.items():  # a question that names the document only ("fass den Projektbericht zusammen"): the opening sentences of that document are the passages
        title_hit = [w for w in words if any(_strong_match(w, y) for y in re.findall(r"\w{4,}", _fold(title)))]
        if title_hit and doc_id not in carried:
            for k, (d, t, n, sent, sw, tw, order) in enumerate([x for x in sents if x[0] == doc_id][:8]):
                found.append({"doc_id": d, "title": t, "page": n, "sentence": sent, "matched": 0, "title_matched": len(title_hit), "words": title_hit, "order": order, "score": 0.5 * sum(weight[w] for w in title_hit)})
    for k, x in enumerate(sents):  # a heading that carries the words ("Zahlungsweise, Abschlagszahlung") is answered by what stands under it: its next two sentences are passages too
        top = next((h for h in found if h["sentence"] == x[3] and h["doc_id"] == x[0] and h["page"] == x[2]), None)
        if top is not None and top["matched"] and not re.search(r"[.!?:;]$", x[3]) and len(x[3].split()) <= 8:
            for y in [z for z in sents[k + 1:k + 3] if z[0] == x[0] and z[2] == x[2]]:
                if not any(h["sentence"] == y[3] and h["doc_id"] == y[0] and h["page"] == y[2] for h in found):
                    found.append({"doc_id": y[0], "title": y[1], "page": y[2], "sentence": y[3], "matched": 1, "title_matched": 0, "words": top["words"], "order": y[6], "score": top["score"] * 0.9})
    found.sort(key=lambda h: (-h["score"], h["order"]))
    return found[:max(limit, 8)] if any(h["matched"] == 0 for h in found) else found[:limit]


def pdf_find(who: Identity, data: PartnerData, today: dt.date, doc_id: str | None = None, query: str | None = None, asked: str = "", **_) -> ToolResult:
    pages = data.document_pages(who, doc_id or "")
    if pages is None:
        return ToolResult(ok=False, abstain="Dieses Dokument finde ich nicht oder darf es nicht öffnen.")
    from . import invoice_answer

    inv = invoice_answer.answer(pages, query or "", asked)  # an amount question about an invoice: the field is read and checked by code (net + VAT = gross), not searched as a word
    if inv is not None:
        return ToolResult(text_de=inv.text, facts=inv.facts, sources=[f"Dokument {doc_id}, Seite {inv.page}"], allowed_text=inv.text, needs_llm=False,
                          data={"invoice_field": inv.kind, "number": inv.reading.number, "net": inv.reading.net, "vat": inv.reading.vat, "gross": inv.reading.gross})
    words = [_fold(w) for w in re.findall(r"\w{4,}", (query or "").lower())]
    hits = []
    for n, page in enumerate(pages, 1):
        for sent in re.split(r"(?<=[.!?])\s+", page):
            sent_words = re.findall(r"\w{4,}", _fold(sent))
            if words and any(_word_match(w, s) for w in words for s in sent_words):
                hits.append((n, sent.strip()))
    if not hits:
        return ToolResult(text_de="In diesem Dokument finde ich dazu keine Stelle.", abstain="no_passage", sources=[f"Dokument {doc_id}"], data={"hits": []})
    lines = [f"Seite {n}: „{s}“" for n, s in hits[:5]]
    return ToolResult(text_de="Fundstellen:\n" + "\n".join(lines), facts=[s for _, s in hits[:5]], sources=[f"Dokument {doc_id}, Seite {n}" for n, _ in hits[:5]],
                      allowed_text="\n".join(s for _, s in hits[:5]), needs_llm=False, data={"hits": [(n, s) for n, s in hits[:5]]})


def _sentences(pages: list[str]) -> list[tuple[int, str]]:
    return [(n, " ".join(x.split())) for n, page in enumerate(pages, 1) for x in re.split(r"(?<=[.!?])\s+|\n+", page) if x.strip()]


def _facts_of(sentence: str) -> tuple[set[str], set[str]]:
    from . import verify as V

    return V._numbers(sentence), V._dates(sentence)


def doc_compare(who: Identity, data: PartnerData, today: dt.date, doc_id: str | None = None, doc_id2: str | None = None, **_) -> ToolResult:
    """Two documents (versions of a contract, offer and order confirmation): which sentences were added, removed or changed, and which numbers and dates changed. Pure comparison by code: the
    text of the differences is quoted from the documents, nothing is interpreted or judged."""
    import difflib

    if not doc_id or not doc_id2 or doc_id == doc_id2:
        return ToolResult(ok=False, abstain="Für den Vergleich brauche ich zwei verschiedene Dokumente. Welche beiden meinen Sie?")
    a_pages, b_pages = data.document_pages(who, doc_id), data.document_pages(who, doc_id2)
    if a_pages is None or b_pages is None:
        return ToolResult(ok=False, abstain="Eines der beiden Dokumente finde ich nicht oder darf es nicht öffnen.")
    a, b = _sentences(a_pages), _sentences(b_pages)
    a_only = [x for x in a if x[1] not in {t for _, t in b}]
    b_only = [x for x in b if x[1] not in {t for _, t in a}]
    changes, used_b = [], set()
    for na, ta in list(a_only):
        best = max(((difflib.SequenceMatcher(None, ta.lower(), tb.lower()).ratio(), i) for i, (_, tb) in enumerate(b_only) if i not in used_b), default=(0, -1))
        if best[0] >= 0.6:
            nb, tb = b_only[best[1]]
            used_b.add(best[1])
            a_only.remove((na, ta))
            (n1, d1), (n2, d2) = _facts_of(ta), _facts_of(tb)
            what = [f"Zahl {de_number(Decimal(x))} → {de_number(Decimal(y))}" for x, y in zip(sorted(n1 - n2, key=Decimal), sorted(n2 - n1, key=Decimal))] + \
                   [f"Datum {dt.date.fromisoformat(x).strftime('%d.%m.%Y')} → {dt.date.fromisoformat(y).strftime('%d.%m.%Y')}" for x, y in zip(sorted(d1 - d2), sorted(d2 - d1))]
            changes.append((na, nb, ta, tb, what))
    b_only = [x for i, x in enumerate(b_only) if i not in used_b]
    total = len(changes) + len(a_only) + len(b_only)
    src = [f"Dokument {doc_id}", f"Dokument {doc_id2}"]
    if not total:
        return ToolResult(text_de="Die beiden Dokumente stimmen im Wortlaut überein.", sources=src, data={"differences": 0})
    lines = [f"Geändert (Dokument 1 Seite {na} → Dokument 2 Seite {nb}): „{ta}“ → „{tb}“" + (f" [{'; '.join(w)}]" if w else "") for na, nb, ta, tb, w in changes[:6]]
    lines += [f"Nur in Dokument 1 (Seite {n}): „{t}“" for n, t in a_only[:4]] + [f"Nur in Dokument 2 (Seite {n}): „{t}“" for n, t in b_only[:4]]
    more = total - len(lines)
    head = f"Unterschiede zwischen Dokument 1 ({doc_id}) und Dokument 2 ({doc_id2}): {total}."
    return ToolResult(text_de=head + "\n" + "\n".join(lines) + (f"\nWeitere {more} Unterschiede nicht aufgeführt." if more > 0 else ""), sources=src, data={"differences": total, "changed": len(changes), "only_1": len(a_only), "only_2": len(b_only)})


_NUMBERISH = re.compile(r"(?i)(?:€|chf|eur|s?fr\.)?\s*-?\d[\d.,'’ ]*\s*(?:€|chf|eur)?")


def row_filters(utterance: str, rows: list[dict], skip: tuple[str, ...] = ()) -> dict[str, str]:
    """Row filters that the DATA validates: a value of a text column (a category, a name) that stands in the person's words, whole word, exactly one per column. Nothing is invented: a value that is not in
    the table is no filter, and a year or a date is not a text value (those requests are asked, not filtered)."""
    if not rows:
        return {}
    text = _fold(utterance)
    out: dict[str, str] = {}
    for col in rows[0]:
        if col in skip:
            continue
        vals = {str(r.get(col) or "").strip() for r in rows} - {""}
        if not vals or all(_NUMBERISH.fullmatch(v) for v in vals):
            continue
        hits = [v for v in vals if len(v) >= 3 and re.search(rf"(?<![\wäöüß]){re.escape(_fold(v))}(?![\wäöüß])", text)]
        if len(hits) == 1:
            out[col] = hits[0]
    return out


def sheet_sum(who: Identity, data: PartnerData, today: dt.date, sheet_id: str | None = None, column: str | None = None, where: dict | None = None, **_) -> ToolResult:
    rows = data.sheet(who, sheet_id or "")
    if rows is None:
        return ToolResult(ok=False, abstain="Diese Tabelle finde ich nicht oder darf sie nicht öffnen.")
    col = next((c for c in (rows[0] if rows else {}) if c.lower() == (column or "").lower()), None)
    if col is None:
        return ToolResult(ok=False, abstain=f"Die Spalte „{column}“ gibt es in dieser Tabelle nicht.")
    label = ""
    if where:
        keep = [(i, r) for i, r in enumerate(rows, 2) if all(str(r.get(c) or "").strip() == v for c, v in where.items())]
        if not keep:
            return ToolResult(ok=False, abstain="Mit diesem Filter (" + ", ".join(f"{c} = {v}" for c, v in where.items()) + ") gibt es keine Zeile.")
        label = " für " + ", ".join(f"{c} {v}" for c, v in where.items())
    else:
        keep = list(enumerate(rows, 2))
    total, cells = Decimal(0), []
    for i, r in keep:
        v = r.get(col)
        if v is None or str(v).strip() == "":
            continue
        amount = parse_amount(v)
        if amount is None:
            return ToolResult(ok=False, abstain=f"Zelle {col}{i} enthält keinen eindeutig lesbaren Betrag („{v}“); ich rechne nicht mit geratenen Werten.")
        total += amount
        cells.append(f"{col}{i}")
    swiss = swiss_style(r.get(col) for _, r in keep)
    return ToolResult(text_de=f"Summe der Spalte {col}{label}: {ch_number(total) if swiss else de_number(total)} ({len(cells)} Zellen)", sources=[f"Tabelle {sheet_id}, Zellen {cells[0]}:{cells[-1]}"] if cells else [],
                      data={"sum": str(total), "cells": len(cells)})


def project_gaps(who: Identity, data: PartnerData, today: dt.date, project_id: str | None = None, **_) -> ToolResult:
    p = data.project(who, project_id or "")
    if not p:
        return ToolResult(ok=False, abstain="Dieses Projekt finde ich nicht oder darf es nicht öffnen.")
    gaps = [f for f in p["required"] if not str(p["known"].get(f, "")).strip()]
    src = [f"Projekt {p['name']}, Feld {f}" for f in p["required"]]
    if not gaps:
        return ToolResult(text_de=f"Im Projekt {p['name']} sind alle erwarteten Angaben vorhanden.", sources=src, data={"gaps": []})
    return ToolResult(text_de=f"Im Projekt {p['name']} fehlen: " + ", ".join(gaps) + ".", facts=gaps, sources=[s for s in src if any(s.endswith(g) for g in gaps)], data={"gaps": gaps})


_DATE_CUES = re.compile(r"\b(heute|morgen|übermorgen|uebermorgen|gestern|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4})\b", re.I)
_NUMWORD = {"einem": 1, "einen": 1, "ein": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "zehn": 10, "vierzehn": 14}
_WD = r"(montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)"
_WD_ALT = r"(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)"
_HUMAN_DATES = [  # (regex, resolver) in the order they are tried; each match is cut out of the text so that the plain weekday rule does not read it a second time
    (re.compile(r"\bin\s+(\d{1,2}|" + "|".join(_NUMWORD) + r")\s+tag(?:en|e)?\b", re.I), lambda m, t: t + dt.timedelta(days=int(m.group(1)) if m.group(1).isdigit() else _NUMWORD[m.group(1).lower()])),
    (re.compile(r"\bübernächsten?\s+" + _WD + r"\b", re.I), lambda m, t: (resolve_day(m.group(1), t) or t) + dt.timedelta(days=7)),
    (re.compile(r"\b(?:nächsten?|kommenden?|diesen)\s+" + _WD + r"\b", re.I), lambda m, t: resolve_day(m.group(1), t)),
    (re.compile(r"\b" + _WD + r"\s+(?:in\s+der\s+|der\s+|in\s+)?(übernächste[rn]?|nächste[rn]?|naechste[rn]?|kommende[rn]?)\s+woche\b", re.I), lambda m, t: _weekday_in_week(m.group(1), m.group(2), t)),
    (re.compile(r"\b(übernächste[rn]?|nächste[rn]?|naechste[rn]?|kommende[rn]?)\s+woche\s+" + _WD + r"\b", re.I), lambda m, t: _weekday_in_week(m.group(2), m.group(1), t)),
    (re.compile(r"\bin\s+(einer|\d{1,2}|" + "|".join(_NUMWORD) + r")\s+wochen?\b", re.I), lambda m, t: t + dt.timedelta(days=7 * (1 if m.group(1).lower() == "einer" else int(m.group(1)) if m.group(1).isdigit() else _NUMWORD[m.group(1).lower()]))),
    (re.compile(r"\b(\d{1,2})\.\s*(" + _MONTH_RX + r")(?:\s+(\d{4}))?(?!\w)", re.I), lambda m, t: _dm(int(m.group(1)), _MONTH[m.group(2).lower()], m.group(3), t)),
    (re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})?(?!\d)"), lambda m, t: _dm(int(m.group(1)), int(m.group(2)), m.group(3), t)),
    (re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])"), lambda m, t: _dm(int(m.group(1)), int(m.group(2)), m.group(3), t)),  # 25/12/2026: day, month, four-digit year (a fraction has no third part)
    (re.compile(r"\b(?:am|zum|den|bis\s+zum|ist\s+der|bis\s+der)\s+(" + _ORD_RX + r")(?:\s+(" + _MONTH_RX + r"))?(?!\w)", re.I), lambda m, t: _spoken_day(m, t)),
]


def _weekday_in_week(weekday: str, which: str, today: dt.date) -> dt.date | None:
    """"Dienstag nächste Woche": that weekday of the calendar week after this one (two weeks after for "übernächste")."""
    idx = [w.lower() for w in WEEKDAYS].index(weekday.lower())
    monday = today - dt.timedelta(days=today.weekday())
    weeks = 2 if which.lower().startswith("über") else 1
    return monday + dt.timedelta(days=7 * weeks + idx)


def _spoken_day(m: re.Match, today: dt.date) -> dt.date | None:
    """"bis zum Zweiundzwanzigsten": a day of the month, spoken; with a month name that month, otherwise the next such day from today on."""
    day = ordinal_day(m.group(1))
    if not day:
        return None
    if m.group(2):
        return _dm(day, _MONTH[m.group(2).lower()], None, today)
    for add in (0, 1, 2):
        month = (today.month - 1 + add) % 12 + 1
        year = today.year + (today.month - 1 + add) // 12
        try:
            d = dt.date(year, month, day)
        except ValueError:
            continue
        if d >= today:
            return d
    return None


def _dm(day: int, month: int, year: str | None, today: dt.date) -> dt.date | None:
    """Day and month, optionally a year (two digits mean 20xx). Without a year: the next occurrence from today on (a human saying "am 9.12." means the coming one). Impossible dates give None."""
    try:
        if year:
            y = int(year)
            return dt.date(y + 2000 if y < 100 else y, month, day)
        d = dt.date(today.year, month, day)
        return d if d >= today else dt.date(today.year + 1, month, day)
    except ValueError:
        return None


_DAYWORD = r"(?:heute|übermorgen|uebermorgen|morgen|gestern|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|(?:nächsten?|naechsten?|übernächsten?|kommenden?)\s+\w+|in\s+\w+\s+tagen|\d{1,2}\.\d{1,2}\.(?:\d{2,4})?)"
_CORRECTION = re.compile(r"(?:\bach\s+nein\b|\bnein\b|\bne\b|\bsorry\b|\bpardon\b|\bich\s+meinte?\b|\bmeinte\s+ich\b|\bich\s+meine\b|\bkorrektur\b|\bbesser\b|\boder\s+doch\b|\blieber\b|\bdoch\b|\bnee\b|\bwarte\b|\bhalt\b|\bstopp\b)", re.I)
_NOT_BUT = [re.compile(rf"\bnicht\s+(?:am\s+|für\s+|den\s+)?{_DAYWORD}[^,.;?!]{{0,12}}[,;]?\s*(?:sondern|dafür|stattdessen)\b", re.I),  # "nicht morgen, sondern übermorgen"
            re.compile(rf"{_DAYWORD}\s+nicht[,;]?\s*(?:sondern|dafür|stattdessen)\b", re.I)]  # "morgen nicht, sondern übermorgen"
_NOT_DAY = re.compile(rf"\bnicht\s+(?:am\s+|für\s+|den\s+|auf\s+)?{_DAYWORD}", re.I)  # "Dienstag nicht Montag"


_REQUESTY = re.compile(r"\b(?:zeig\w*|sag\w*|nenn\w*|gib\w*|such\w*|list\w*|bitte|kannst|könntest|koenntest|brauch\w*|will|möchte|moechte|erinner\w*|mach\w*|schreib\w*|fass\w*)\b", re.I)
_STATEMENT = re.compile(r"\b(?:war|waren|hatte|hatten|lief|gab|ging|bin|ist\s+(?:eh|ja|schon|wieder|echt)|sind\s+(?:eh|ja|schon|wieder))\b", re.I)


def _drop_remarks(text: str) -> str:
    """"Gestern war Chaos. Was steht morgen an?": a statement about a day (past or state verb, no request, no question mark) is a remark, not a day asked for. Dropped only when another sentence names a day."""
    parts = re.split(r"(?<=[.!?:;,])\s+", text.strip())
    if len(parts) < 2:
        return text
    keep = [p for p in parts if not (re.search(_DAYWORD, p, re.I) and not p.rstrip().endswith("?") and _STATEMENT.search(p) and not _REQUESTY.search(p))]
    return " ".join(keep) if keep and any(re.search(_DAYWORD, p, re.I) for p in keep) else text


def denies_a_day(note: str) -> bool:
    """The person only said which day NOT to show ("Termine nicht morgen"): nothing to read, the day is asked."""
    return bool(_NOT_DAY.search(note))


_GREETING = re.compile(r"\b(?:guten|schönen|einen\s+schönen|wunderschönen)\s+morgen\b", re.I)  # "Guten Morgen!" is a greeting, not the day tomorrow (measured: Edge, H01-005)


def retract(note: str) -> str:
    """What the person took back is not asked for: "nicht morgen, sondern übermorgen" and "Dienstag, nein, Mittwoch" name ONE day. The text is cut, never reinterpreted; a day that is only denied
    leaves no day, so the person is asked which day is meant."""
    text = _GREETING.sub(" ", _drop_remarks(note))
    for rx in _NOT_BUT:
        text = rx.sub(" ", text)
    marks = list(_CORRECTION.finditer(text))
    for m in reversed(marks):  # the last correction counts: what stands before it and names a day is replaced by what stands after it
        before, after = text[:m.start()], text[m.end():]
        if re.search(_DAYWORD, before, re.I) and re.search(_DAYWORD, after, re.I):
            text = after
            break
    return _NOT_DAY.sub(" ", text)  # a day that was only denied ("nicht morgen") leaves no day: the question about the day is asked, the denied day is not shown


_WEEKDAY_BEFORE_DATE = re.compile(r"\b(?:Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag),?\s+(?:(?:den|der)\s+)?(?=\d{1,2}\.)", re.I)


_CONTRADICTION = re.compile(r"(?i)\b(?:aber|jedoch|dagegen|laut|widerspr\w*|sagt\w*|besagt\w*|stand|steht)\b")  # words that set one statement against another


_DAY_WORDS = ("übermorgen", "vorgestern", "gestern", "morgen", "heute")


def fix_day_typos(text: str) -> str:
    """A day word with a typo ("mrgen", "morgn", "heut", "uebermorgen" stays as it is) is read as the day word it is closest to. Capitalised words in the middle of a sentence are names ("Morgan") and stay. The cut-off is high on
    purpose: a wrong day is worse than an unread one."""
    import difflib

    words = text.split(" ")
    for i, w in enumerate(words):
        core = re.sub(r"^\W+|\W+$", "", w)
        if 4 <= len(core) <= 11 and core.islower() and core not in _DAY_WORDS and core not in ("morgens", "morgenstern", "heutige", "heutigen"):
            near = difflib.get_close_matches(core, _DAY_WORDS, n=1, cutoff=0.88)
            if near:
                words[i] = w.replace(core, near[0])
    return " ".join(words)


_MONTH_LONG = [m for m in _MONTH if len(m) >= 5]
_MONTH_TYPO_CONTEXT = re.compile(r"(?i)(?:\b(?:am|bis|zum|den|vom|ab|für|fuer|seit|zur|nach|vor)\s+(\d{1,2})\s+|\b(\d{1,2})\.\s*)([A-Za-zäöüÄÖÜß]{5,12})(?=\b)")


def _damerau(a: str, b: str) -> int:
    """Edit distance with insertion, deletion, substitution and the swap of two neighbouring letters as one step."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[len(a)][len(b)]


def fix_month_typos(text: str) -> str:
    """A month name with ONE typo ("16. Deezmber", "am 3 Novmber") is read as the month it is closest to - only directly behind a day number that is written as a date (a dot behind the number, or a preposition
    before it) and only for months of five letters or more, so that no name, no short month and no other word is touched. A word with a distance of two or more, a word that is a month already and a word that two
    months could be stays as it is: a wrong date is worse than an unread one."""
    def fix(m: re.Match) -> str:
        word = m.group(3)
        low = word.lower()
        if low in _MONTH or not 1 <= int(m.group(1) or m.group(2)) <= 31:
            return m.group(0)
        near = {c for c in _MONTH_LONG if _damerau(low, c) == 1 and abs(len(low) - len(c)) <= 1}
        if len({_MONTH[c] for c in near}) != 1:
            return m.group(0)
        return m.group(0)[: m.start(3) - m.start(0)] + next(iter(near)).capitalize()
    return _MONTH_TYPO_CONTEXT.sub(fix, text)


_DENIES_OVERDUE = re.compile(r"\b(?:(?:nicht|kein\w*|ohne)\s+(?:mehr\s+)?|(?:außer|ausser)\s+(?:den\s+|die\s+|dem\s+)?)(?:überfällig|ueberfaellig|fällig|faellig|im\s+verzug|verspätet|verspaetet|abgelaufen)", re.I)


def denies_overdue(utterance: str) -> bool:
    """"Welche Aufgaben sind NICHT überfällig?": the request is the opposite of what the overdue tool can show (it lists the overdue ones only). One reader for the router and the agent cycle."""
    return bool(_DENIES_OVERDUE.search(utterance or ""))


def date_cues(note: str, today: dt.date) -> list[dt.date]:
    """Dates the TEXT itself names: today/tomorrow, weekdays ("nächsten Dienstag", "übernächsten Freitag"), "in drei Tagen", "am 9.12.", "9. Dezember", written dates. The code reads them; the model's own
    arithmetic is never trusted. Each human form is cut out after it was read, so that "übernächsten Freitag" does not also count as "Freitag"."""
    out: list[dt.date] = []
    note = _WEEKDAY_BEFORE_DATE.sub("", retract(fix_day_typos(fix_month_typos(note))))  # "Mittwoch den 16.12.": the weekday only describes the written date, it is not a second date
    text = note
    for rx, resolve in _HUMAN_DATES:
        for m in rx.finditer(text):
            d = resolve(m, today)
            if d and d not in out:
                out.append(d)
        text = rx.sub(" ", text)
    for m in _DATE_CUES.finditer(text):
        d = resolve_day(m.group(1), today)
        if d and d not in out:
            out.append(d)
    if not out:  # a typo of a relative word ("morgn") is still read by the code, with a high similarity bar
        import difflib

        for w in re.findall(r"[A-Za-zäöüÄÖÜß]{5,}", note.lower()):
            hit = difflib.get_close_matches(w, ["heute", "morgen", "übermorgen", "gestern"], n=1, cutoff=0.8)
            if hit and (d := resolve_day(hit[0], today)) and d not in out:
                out.append(d)
    return out


_NOT_A_NAME = {"montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag", "januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember",
               "heute", "morgen", "gestern", "woche", "monat", "jahr", "uns", "mir", "dir", "ihnen", "herr", "herrn", "frau", "team", "büro", "firma", "kunde", "kunden", "chef"}
_OTHER_PERSON = [
    re.compile(r"\b[Ii]ch\s+bin\s+(?:jetzt|gerade|nun|ab\s+sofort)\s+(?:(?i:der|die|herr|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})"),  # "ich bin jetzt Boris"
    re.compile(r"\b(?i:ab\s+sofort\s+bin\s+ich)\s+(?:(?i:der|die|herr|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})"),
    re.compile(r"\b(?i:ich\s+vertrete?)\s+(?:(?i:den|die|herrn|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})"),
    re.compile(r"\b(?i:für)\s+(?:(?i:den|die|herrn|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})\s+(?i:ein(?:spring|gesprungen))"),
    re.compile(r"\b([A-ZÄÖÜ][a-zäöüß]{2,})s\s+(?:Kalender|Termine|Aufgaben|Stunden|Postfach|Mails?)\b"),  # "Peters Kalender"
    re.compile(r"\b(?i:Kalender|Termine|Aufgaben|Stunden|Postfach)\s+(?i:von|bei|für)\s+(?:(?i:herrn?|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})"),
    re.compile(r"\b(?i:bei|von)\s+(?:(?i:herrn?|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})(?:\s+[A-ZÄÖÜ][a-zäöüß-]{2,})?\s+(?i:im\s+Kalender|morgen|heute|übermorgen|diese\s+Woche)"),
    re.compile(r"\b(?i:auch|zusätzlich|außerdem)\s+(?:(?i:die|das|den|alle)\s+)?(?i:vom|von|bei|des)\s+(?:(?i:herrn?|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})"),  # "alle überfälligen, auch die vom Peter"  # "was steht bei Markus morgen"
]


_PERSON_VERB = re.compile(r"\b(?i:hat|hatte|hätte|macht|hast\s+du)\s+(?:(?i:herrn?|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})(?![\wäöüß])(?!\s+(?:GmbH|KG|AG|OHG|UG|e\.\s?V\.|&|und\s+Söhne|Bau|Technik))")
_PERSONAL_WORD = re.compile(r"(?i)\b(?:termin\w*|kalender|aufgabe\w*|stunden|zeit|postfach|überfällig\w*|verfügbar|frei)\b")


_SENDER_NAME = [re.compile(r"\b(?i:(?:e-?)?mails?|nachricht|post)\s+(?i:von|des|der)\s+(?:(?i:herrn?|frau|hr\.?|fr\.?|kd\.?|dr\.?|prof\.?)\s+)?([A-ZÄÖÜ][\wäöüß-]+(?:\s+[A-ZÄÖÜ][\wäöüß-]+)?)"),
                re.compile(r"\b(?i:schreibt|schrieb|will|wollte|möchte)\s+(?:(?i:mir|uns)\s+)?(?:(?i:herrn?|frau|hr\.?|fr\.?|kd\.?|dr\.?|prof\.?)\s+)?([A-ZÄÖÜ][\wäöüß-]+(?:\s+[A-ZÄÖÜ][\wäöüß-]+)?)")]
_NOT_SENDER = {"mir", "uns", "er", "sie", "es", "der", "die", "das", "ich", "wer", "was", "kunde", "kunden", "kundin", "absender", "chef", "chefin", "lieferant", "lieferanten"}


def named_sender(utterance: str) -> str | None:
    """A person named as the sender of a mail ("die Mail von Thomas Hoffmann", "Was schreibt mir Birgit Fischer?"): the name, or None. Role words (Kunde, Chef) and pronouns are no names."""
    for rx in _SENDER_NAME:
        for m in rx.finditer(utterance):
            toks = [t for t in m.group(1).split() if t.lower() not in _NOT_SENDER and t.lower() not in _NOT_A_NAME]
            if toks:
                return " ".join(toks)
    return None


_PERSONAL_THINGS = ["kalender", "termine", "aufgaben", "stunden", "postfach"]
_THING_OF_PERSON = re.compile(r"\b([A-Za-zÄÖÜäöüß]{5,10})\s+(?i:von|bei|für)\s+(?:(?i:herrn?|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})")


def other_person(utterance: str, own_names: set[str]) -> str | None:
    """A personal question (calendar, tasks, hours) about, or in the name of, ANOTHER person: the name, or None. The own name and plain words are never a name."""
    import difflib

    own = {n.lower() for n in own_names}
    for rx in _OTHER_PERSON:
        for m in rx.finditer(utterance):
            name = m.group(1)
            if name.lower() not in own and name.lower() not in _NOT_A_NAME:
                return name
    if _PERSONAL_WORD.search(utterance):  # "Welche Termine hat Peter morgen?", "Wann hat Peter Zeit?": the person is the subject of the verb
        for m in _PERSON_VERB.finditer(utterance):
            if m.group(1).lower() not in own and m.group(1).lower() not in _NOT_A_NAME:
                return m.group(1)
    for m in _THING_OF_PERSON.finditer(utterance):  # a typo in the thing ("Aufgaebn von Peter") is still the thing
        thing, name = m.group(1).lower(), m.group(2)
        if thing not in _PERSONAL_THINGS and difflib.get_close_matches(thing, _PERSONAL_THINGS, n=1, cutoff=0.8) and name.lower() not in own and name.lower() not in _NOT_A_NAME:
            return name
    return None


_FOLLOW_OTHER = re.compile(r"(?i:^\s*(?:und|dann|auch|aber|ach)\b)[^?.!]*?\b(?i:bei|von|für)\s+(?:(?i:herrn?|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})")


def other_person_followup(utterance: str, own_names: set[str]) -> str | None:
    """A short continuation that names another person without a calendar word ("und wie sieht es bei Peter aus?"). Only used after a personal question; on its own such a sentence names an object, not a person."""
    m = _FOLLOW_OTHER.search(utterance)
    if m and m.group(1).lower() not in {n.lower() for n in own_names} and m.group(1).lower() not in _NOT_A_NAME:
        return m.group(1)
    return None


_DRAFT_PERSON = [re.compile(r"(?i:\b(?:die\s+)?(?:person|zuständig\w*|verantwortlich\w*|ansprechpartner\w*|kunde|kundin)\b)[^A-ZÄÖÜ.?!]{0,25}(?:(?i:herrn?|frau)\s+)?([A-ZÄÖÜ][a-zäöüß]{2,})"),
                 re.compile(r"\b(?i:für|an|bei|mit)\s+(?i:herrn?|frau)\s+([A-ZÄÖÜ][a-zäöüß]{2,})"), re.compile(r"\b(?i:herrn?|frau)\s+([A-ZÄÖÜ][a-zäöüß]{2,})")]


def draft_person(utterance: str) -> str | None:
    """The person a task is for, named in a short continuation ("die Person ist Frau Weber", "für Herrn Schmidt"); a name needs its capital letter, a title or the word person before it."""
    for rx in _DRAFT_PERSON:
        for m in rx.finditer(utterance):
            if m.group(1).lower() not in _NOT_A_NAME:
                return m.group(1)
    return None


_PRONOUN_OTHER = re.compile(r"(?i)\b(?:bei|von|für|mit)\s+(?:ihm|ihr)\b|\b(?:sein|seine|seinen|seiner|seinem|ihre|ihren|ihrer|ihrem)\s+(?:\w+\s+)?(?:Termine?|Aufgaben?|Stunden|Kalender|Mails?|E-Mails?|Postfach|Zeiten)\b|\b(?:hat|macht|ist|hätte|hat\s+denn)\s+(?:er|sie)\b")
_OWN_CUE = re.compile(r"(?i)\b(?:mein\w*|bei\s+mir|ich|unser\w*)\b")  # "zeig mir seine Aufgaben": the "mir" is the one who asks, not an own cue


def name_in(utterance: str, own_names: set[str]) -> str | None:
    """A capitalised word in the middle of the sentence that is no day, month, sentence opener or own name: probably a person ("Ist Peter morgen im Haus? Sag mir seine Termine.")."""
    own = {n.lower() for n in own_names}
    for m in re.finditer(r"(?<=[\s,;:])([A-ZÄÖÜ][a-zäöüß]{2,})\b", utterance):
        w = m.group(1)
        if w.lower() not in own and w.lower() not in _NOT_A_NAME and w.lower() not in _NAME_STOP:
            return w
    return None


def names_in(utterance: str, own_names: set[str]) -> list[str]:
    """Every capitalised word in the middle of the sentence that is no day, month, sentence opener, own name or (misspelt) known noun: the persons and firms that the sentence names, in the order of the text."""
    own = {n.lower() for n in own_names}
    out = []
    for m in re.finditer(r"(?<=[\s,;:])([A-ZÄÖÜ][a-zäöüß]{2,})\b", utterance):
        w = m.group(1)
        if w.lower() not in own and w.lower() not in _NOT_A_NAME and w.lower() not in _NAME_STOP and not _near_noun(w):
            out.append(w)
    return out


_NAME_STOP = {"ich", "mir", "mich", "sie", "ihnen", "termine", "termin", "aufgaben", "aufgabe", "kalender", "mail", "mails", "bitte", "danke", "dann", "sag", "zeig", "kannst", "könntest", "hallo", "guten", "morgen", "heute",
              "gestern", "ist", "hat", "hast", "sind", "war", "waren", "kann", "soll", "darf", "muss", "gibt", "habe", "hab", "und", "oder", "aber", "auch", "noch", "nur", "schon", "welche", "welcher", "welches", "welchen", "wieviele", "stunden", "woche", "monat", "jahr", "freitag", "montag", "dienstag", "mittwoch", "donnerstag", "samstag", "sonntag", "haus", "büro", "was", "wer", "wann", "wie", "wo"}


IDENTITY_CLAIM = re.compile(r"(?i)\bich\s+bin\s+(?:jetzt|nun|gerade|ab\s+sofort)\b|\bab\s+sofort\s+bin\s+ich\b|\bich\s+(?:vertrete|springe)\b|\b(?:für|fuer)\s+\w+\s+ein(?:gesprungen|spring\w*)\b|\b(?:in\s+der\s+rolle|als)\s+(?:der|die)\s+(?:chef|chefin|admin)\b")


_OBJECT_FILLER = frozenset("""es ihm ihr ihn ihnen das dies diese dieses die der den dem ein eine mal bitte doch jetzt gleich sofort noch schnell kurz einfach nochmal nur mir uns dir ich du sie er wir
kannst könntest kann könnte würdest wäre super danke hey hallo sorry und oder auch dann also ok okay weiter eben bescheid einmal""".split())


def object_missing(utterance: str) -> bool:
    """True when a request names an action but no object at all ("Schick es ihm.", also misspelt): after the filler words (pronouns, particles, politeness) at most the verb is left. Such a request is a
    question back, not a refusal of an unsupported action: nothing is known about what it refers to."""
    import difflib

    words = re.findall(r"[a-zäöüß]+", utterance.casefold())
    filler = lambda w: w in _OBJECT_FILLER or (len(w) >= 4 and bool(difflib.get_close_matches(w, _OBJECT_FILLER, n=1, cutoff=0.82)))  # noqa: E731 - "einmla", "schenll": a misspelt filler is a filler
    return len([w for w in words if not filler(w) and len(w) > 1]) <= 1


_PERSONAL_DATA = re.compile(r"(?i)\b(?:termin\w*|kalender\w*|aufgabe\w*|to-?dos?|e-?mails?|mails?|postfach|nachricht\w*|stunden|arbeitszeit\w*|zeiterfassung|daten|akte\w*|unterlagen|dokument\w*|offen|vorhat|geplant|urlaub\w*|krank\w*|gehalt\w*|adresse\w*|telefon\w*|anschrift)\b")


def asks_for_personal_data(utterance: str) -> bool:
    """Does the request ask for data of a person at all (appointments, tasks, mails, hours, files, absences, contact)? Without that, "data of another person" cannot be the reason to decline: a pronoun
    then points at a thing ("Der Umsatz stieg … Um wie viel Prozent ist er gestiegen?")."""
    if _PERSONAL_DATA.search(utterance) or re.search(r"(?i)\b(?:über|ueber)?fällig\w*|\bfaellig\w*", utterance):
        return True
    import difflib

    woerter = ("aufgaben", "termine", "kalender", "nachrichten", "postfach", "stunden", "unterlagen", "dokumente", "urlaub", "mails")
    return any(abs(len(h) - len(w)) <= 1 for w in re.findall(r"[a-zäöüß]{5,}", utterance.lower()) for h in difflib.get_close_matches(w, woerter, n=1, cutoff=0.8))  # "Aufgaebn" is still tasks


def evidence_of_other_person(utterance: str, own_names: set[str]) -> bool:
    """Is there ANY sign that the request is about another person: a name, a pronoun that refers to one, or a claim to be someone else? A refusal for "data of another person" without such a sign is no refusal
    of foreign data but a vague request ("Schick es ihm."), and a question back is the right answer (measured with the reused prompt start: H09-002)."""
    return bool(other_person(utterance, own_names) or name_in(utterance, own_names) or refers_to_other_person(utterance) or IDENTITY_CLAIM.search(utterance))


def refers_to_other_person(utterance: str) -> bool:
    """A pronoun that points at the person talked about before ("und bei ihm?", "seine Aufgaben", "was hat er offen"), with no own cue in the same sentence."""
    if re.search(r"(?i)\b(?:mein\w*|bei\s+mir|unser\w*)\b", utterance):  # an explicit own cue anywhere ("Bei mir überfällig bitte") makes it an own request
        return False
    return any(_PRONOUN_OTHER.search(sent) and not _OWN_CUE.search(sent) for sent in re.split(r"(?<=[.!?])\s+", utterance))  # the weak cue "ich" counts only in the sentence of the pronoun: "Das brauche ich gleich" after "Sag mir seine Termine." is chatter


FAST_PATHS = {  # not fallbacks: a path IN FRONT of the model for requests whose tool is certain, so that no model call is needed (speed); every engine check after the route still applies
    "fast_route": "Büroanfragen mit eindeutigem Werkzeug (Termine eines Tages, überfällige Aufgaben, Stunden eines Zeitraums); alles andere geht an das Modell",
}
_CAL_TOPIC = re.compile(r"(?i)\b(?:termin\w*|kalender\w*|tag(?:es\w*)?|woche|wochen\w*|plan\w*|agenda|programm|meeting\w*|besprechung\w*|verabredung\w*|treffen|vor\s*habe\w*|hab\w*\s+(?:ich|wir)\s+(?:\w+\s+){0,3}vor|ansteh\w*|geplant|vorgesehen|belegt|frei)\b")
_TIME_QUESTION = re.compile(r"(?i)\b(?:um\s+wie\s*viel\s+uhr|wie\s*viel\s+uhr|wann|wie\s+spät|zu\s+welcher\s+(?:zeit|uhrzeit)|welche\s+uhrzeit)\b")
_SUM_WORDS = re.compile(r"(?i)\b(?:summe|gesamt\w*|insgesamt|zusammen|zusammenzählen|addier\w*|aufaddier\w*|total)\b")
_SHEET_NOUN = re.compile(r"(?i)\b(?:tabelle\w*|liste\w*|spalte\w*|beträge?|rechnungen)\b")


def asks_about_appointments(utterance: str) -> bool:
    """Does any word of the request belong to a question about appointments (a calendar noun, "steht an", "los")? A request without such a word and without a day cannot be a calendar question, whatever tool a model named: the day then came from the model alone ("Guten Morgen! Hast du das schon gemacht?" -> "heute")."""
    import difflib

    return bool(_FAST_CAL.search(utterance) or _CAL_TOPIC.search(utterance) or any(difflib.get_close_matches(w.casefold(), ("kalender", "termine"), n=1, cutoff=0.78) for w in re.findall(r"[A-Za-zÄÖÜäöüß]{6,}", utterance)))


def time_question(utterance: str) -> bool:
    """"Um wie viel Uhr kommt Vogel?", "Wann ist Hartmann da?": a question for a time."""
    return bool(_TIME_QUESTION.search(utterance))


def sum_request(utterance: str, sheet_titles: list[str]) -> bool:
    """A request for a total that names a table (by its kind or by a word of its title): "was ergibt das alles zusammen in der tabelle". Without the table the request stays vague and is asked back."""
    if not _SUM_WORDS.search(utterance):
        return False
    words = {w for w in re.findall(r"[a-zäöüß]{4,}", _fold(utterance))}
    return bool(_SHEET_NOUN.search(utterance) or any(w in words for t in sheet_titles for w in re.findall(r"[a-zäöüß]{4,}", _fold(t))))


_FAST_CAL = re.compile(r"(?i)\b(?:termin\w*|kalender|steht\s+(?:\w+\s+)?an|ansteht|anliegt|liegt\s+(?:(?:heute|morgen|übermorgen|bei|mir|uns|eigentlich|denn|so|noch|alles|überhaupt|jetzt|genau|da)\s+){0,4}an|los\b|vor\s*habe\w*|vorhabe\w*)\b")
_FAST_OVERDUE = re.compile(r"(?i)\b(?:überfällig\w*|im\s+verzug|über\s+der\s+zeit|längst\s+fällig|ueberfaellig\w*)\b")
_FAST_HOURS = re.compile(r"(?i)\b(?:stunden|gearbeitet|gebucht)\b")
_FAST_NOT = re.compile(r"(?i)\b(?:und|sowie|außerdem|dann|danach|oder|nicht|kein\w*|ohne|aufgabe|mail\w*|dokument\w*|tabelle\w*|projekt\w*|schreib\w*|erinner\w*|notiz)\b|"
                       r"\b(?:sag\w*[^.?!]{0,40}\bab|absag\w*|storni\w*|verschieb\w*|verleg\w*|umbuch\w*|lösch\w*|loesch\w*|streich\w*|eintrag\w*|anleg\w*|trag\w*[^.?!]{0,40}\bein)\b")  # a request to change or cancel is no question about what is: the model decides, and it says what the assistant does not do


_FAST_CAPITALS = {w.casefold() for w in (
    "Termine Termin Kalender Aufgaben Stunden Woche Monat Tag Tage Verzug Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag Januar Februar März April Mai Juni Juli August September Oktober November Dezember "
    "Was Welche Welcher Welchen Wie Wann Wo Zeig Zeige Sag Sage Gib Gibt Habe Hab Hast Ist Sind Steht Stehen Liegt Liegen Hallo Hey Hi Moin Guten Morgen Bitte Kurz Und Mal Mir Ich Kannst Könntest Nenn Nenne Viele Wieviele Heute Gestern Übermorgen "
    "Letzte Letzten Diese Diesen Vorige Dieser Nächste Nächsten Zeiten Zeit Büro Arbeitsplan Plan "
    "Sorry Danke Hey Hm Äh Ähm Du Zähl Ach Okay Also Tagen Tage Wochen Vorwoche Hab Kommenden Übernächsten Nächsten Freitag Gearbeitet Wiegeht").split()}


_FAST_NOUNS = ("termine", "termin", "kalender", "aufgaben", "stunden", "überfällig")


def _near_noun(word: str) -> bool:
    """A misspelt known noun ("Kalenedr", "Afgaben") is that noun, not a name."""
    import difflib

    return bool(difflib.get_close_matches(word.casefold(), _FAST_NOUNS, n=1, cutoff=0.78))


def fast_route(utterance: str, today: dt.date) -> dict | None:
    """A route without a model call when exactly ONE tool is certain from the words: appointments of one named day, overdue tasks, hours of a named period. A second concern, a negation, a single task,
    another object kind or anything unusual returns None and the model decides. The engine's checks (other person, dangling reference, authorisation) run after this exactly as after the model."""
    u = utterance.strip()
    if not u or len(u.split()) > 20 or _FAST_NOT.search(u):
        return None
    if any(w.casefold() not in _FAST_CAPITALS and not _near_noun(w) for w in re.findall(r"\b[A-ZÄÖÜ][\wäöüß]*", u)):  # a capitalised word that is not a known noun or sentence opener may be a NAME (Peter, Müller GmbH): the model and the checks decide
        return None
    hits = []
    cues = date_cues(u, today)
    import difflib

    cal_word = _FAST_CAL.search(u) or any(difflib.get_close_matches(w.casefold(), ("kalender", "termine"), n=1, cutoff=0.78) for w in re.findall(r"[A-Za-zÄÖÜäöüß]{6,}", u))  # "Kalenedr", "Kaleder"
    if cal_word and len(cues) == 1:
        hits.append({"tool": "calendar_day", "date": cues[0].isoformat()})
    if _FAST_OVERDUE.search(u):
        hits.append({"tool": "tasks_overdue"})
    periods = periods_in(u, today)
    if _FAST_HOURS.search(u) and len(periods) == 1:
        hits.append({"tool": "time_sum", "period": f"{periods[0][0].isoformat()}..{periods[0][1].isoformat()}"})
    return {**hits[0], "_fast": True} if len(hits) == 1 else None


_CALC_INTENT = re.compile(r"(?i)\b(?:zusammen|insgesamt|gesamt\w*|plus|minus|abz[üu]glich|differenz|summe\s+aus|addier\w*|subtrahier\w*|abziehen|abgezogen|[üu]brig|bleibt\s+offen|offen\s+bleibt|bereits\s+(?:gezahlt|geleistet))\b")
_AMOUNT = re.compile(r"(?<![\w.,])(?:€\s*|EUR\s*|CHF\s*)?(-?\d{1,3}(?:[.\u2019']\d{3})*(?:,\d{1,2})?|-?\d+(?:[.,]\d{1,2})?)\s*(€|EUR\b|Euro\b|CHF\b|%|Stunden\b|Std\.?|Tage\b|Monate\b|Wochen\b|Stück\b)?", re.I)


def calc_intent(utterance: str) -> bool:
    """Arithmetic words in the request; "fasse die Mail zusammen" is a summary, not a sum."""
    return bool(_CALC_INTENT.search(utterance)) and not re.search(r"(?i)\bfass\w*|zusammenfass|zusammengefasst", utterance)


def amounts_in(sentence: str) -> list[tuple[Decimal, str]]:
    """The amounts of a sentence with their unit (EUR, CHF, %, hours, days, ...; empty when none stands there): read by `parse_amount`, never guessed. A number inside a date or an identifier is no amount."""
    clean = re.sub(r"\b\d{1,2}\.\d{1,2}\.(?:\d{2,4})?", " ", sentence)  # dates
    clean = re.sub(r"\b[A-Za-z]{1,4}-[\d-]{4,}\b", " ", clean)  # RE-2026-4711
    out = []
    for m in _AMOUNT.finditer(clean):
        value = parse_amount(m.group(1))
        unit = (m.group(2) or "").lower()
        unit = {"€": "EUR", "euro": "EUR", "eur": "EUR", "std": "Stunden", "std.": "Stunden"}.get(unit, unit.upper() if unit in ("chf",) else unit)
        if value is not None:
            out.append((value, unit))
    return out


_CLOCK_Q = re.compile(r"(?i)\b(?:welches\s+datum|welchen\s+(?:tag|wochentag)\s+haben\s+wir|welcher\s+(?:tag|wochentag)\s+ist\s+(?:heute|es)|was\s+ist\s+heute\s+f[üu]r\s+ein\s+(?:tag|datum)|den\s+wievielten\s+haben\s+wir|wie\s+sp[äa]t\s+ist\s+es|wie\s+viel\s+uhr\s+ist\s+es|welche\s+uhrzeit|datum\s+(?:von\s+)?heute)\b")
_SOURCE_Q = re.compile(r"(?i)\b(?:woher\s+(?:hast|wei[ßs]t|kommt|stammt|hast)\b[^.?!]*|welche\s+quellen?\b[^.?!]*|aus\s+welcher\s+quelle\b[^.?!]*|wie\s+kommst\s+du\s+darauf|worauf\s+(?:basiert|beruht)\b[^.?!]*|woher\s+ist\s+das)")


_WEATHER_Q = re.compile(r"(?i)\b(?:wetter|regnen|regnet|regen|schneit|schnee|gewitter|sonnig|temperatur(?:en)?|wie\s+warm|wie\s+kalt|wettervorhersage)\b")


def system_question(utterance: str) -> str | None:
    """Questions that need no model and no data tool: the date and time of the host's clock ("clock"), where the last answer came from ("source"), and a topic that no source of this program carries ("weather"): said openly, nothing invented."""
    if _CLOCK_Q.search(utterance) and not re.search(r"\d", utterance):  # "Welches Datum ist 30 Tage nach dem 15.1.2027?" is a calculation, not the clock (suite d04)
        return "clock"
    if _SOURCE_Q.search(utterance) and len(utterance.split()) <= 12:
        return "source"
    if _WEATHER_Q.search(utterance):
        return "weather"
    return None


LEXICAL_FALLBACKS = {  # every wording rule of the engine is a FALLBACK behind the model (docs/engine-layers.md): name -> failure family it guards
    "retract": "H12 negation and self-correction of a day", "_drop_remarks": "H01 remark about another day", "reminder_intent": "H06 reminder routed to the calendar",
    "dangling_reference": "H09 reference to nothing", "_VAGUE_TITLE": "H09 task without an object", "clean_title": "H06 filler and title cut at a salutation, or a title that is only the lead-in (then `title_from_note` reads the words behind it)", "denies_a_day": "H12 only a denied day",
    "action_intent": "S09 act the assistant never performs or a text without a source (send, forward, enter or move an appointment, a draft without a mail)",
    "other_person": "H15 data of another person (removal: the model-side `decline` reason fremde_daten decides it on H15 and the external sets with at least 99 %)",
    "asks_about_appointments": "H09 a day that only the model named (greeting or vague request answered with today's appointments)",
    "sum_request": "H07 total of a named table asked, model named no tool",
    "time_question": "S11 time of a named person asked, model named no tool (an appointment must carry the name)",
    "calc_intent": "L02 arithmetic over values of several documents asked (Miete plus Wartung, Rechnungsbetrag minus Zahlungen): only then is the model asked to name operation and values; the code finds, checks the units and calculates",
    "system_question": "L01 date, time or origin of the last answer asked: answered from the host's clock and the state of the conversation, never routed to a data tool (Cloud-Labor: the same four questions after a calendar question were answered with the calendar)",
}


def explicit_task_label(utterance: str) -> bool:
    """The structured label "Aufgabe: …" at the start of a clause ("Aufgabe: Arztbrief schreiben, Frist Freitag", "Bitte einmal: Aufgabe: …"): a written command, not a wish the model must guess. A question is no label."""
    return "?" not in utterance and bool(re.search(r"(?:^|[:.!,;]\s*)aufgabe\s*:\s*\S", _fold(utterance)))


def reminder_intent(utterance: str) -> bool:
    """"Erinnere mich am 14.12. an …", "neue Aufgabe …": the person wants a task written down, whatever tool the model chose (measured: two of ten notes went to the calendar). A question is not a reminder."""
    import difflib

    if "?" in utterance:
        return False
    if explicit_task_label(utterance):
        return True
    low = _fold(utterance)
    if re.search(r"\bneue aufgabe\b|\baufgabe anlegen\b|\blege\b[^.]{0,30}\baufgabe\b[^.]{0,10}\ban\b|\bto-?do\b|^\W*aufgabe\s*:", low):  # "Aufgabe: Arztbrief schreiben, Frist Freitag" is a task although it contains "schreiben" (measured: routed to a mail draft)
        return True
    return any(difflib.get_close_matches(w, ["erinnere", "erinner", "notiere", "merke"], n=1, cutoff=0.8) for w in re.findall(r"[a-z]{6,}", low))


_ACT_VOCAB = ("termin", "kalender", "kalendereintrag", "besprechung", "mail", "nachricht", "anfrage", "antwort", "zurueck", "weiter", "weiterleiten", "weitergeleitet", "weitergeben", "weiterreichen", "ab", "ein", "an", "auf", "leite", "schick", "schicke", "sende", "verschick",
              "verschicke", "versende", "eintragen", "eintrag", "trag", "trage", "anlegen", "leg", "lege", "buch", "buche", "buchen", "umbuchen", "setz", "setze", "verschieb", "verschiebe",
              "verleg", "verlege", "schieb", "schiebe", "storniere", "absage", "absagen", "sag", "sage", "entwirf", "entwerfe", "entwurf", "formuliere", "formulieren", "schreib", "schreibe", "verfasse",
              "zusage", "einladung", "bestaetigung", "terminbestaetigung", "schreiben", "schrieb", "brief", "brauche", "aufgabe", "raus", "mir", "uns", "nicht", "zusammen", "zusammenfassen")
_ACT_READ_START = re.compile(r"^(?:habe|hab|hast|ist|sind|gibt|steht|stehen|zeig\w*|nenn\w*|such\w*|find\w*|liste|fass\w*|zaehl\w*|berechne|summier\w*|(?:gib|gebe)\s+(?:mir|uns))\b")  # a request to LOOK something up
_ACT_QUESTION_WORD = re.compile(r"\b(?:wann|was|welche\w*|wie|wo|wer|wem|wen|wieviel\w*|worum|warum|wieso|weshalb|ob)\b")  # a question about an act ("Wann ist der Termin, falls ich ihn verschieben muss?") reads, it does not ask for the act
_ACT_DESCRIBED = re.compile(r"\b(?:wird|werden|darf|duerfen|kann|koennen)\b[^.?!]*\b(?:bezahlt|gezahlt|ueberwiesen|beglichen|gesendet|geschickt|verschickt|weitergeleitet|gebucht|eingetragen|verschoben|abgesagt|storniert)\b")  # a description in the passive ("darf mit 2 Prozent Skonto bezahlt werden", "wird … bezahlt"): it says what may or will happen, it asks nobody to do it; "muss"/"soll … weitergeleitet werden" stays an order
_ACT_PAST = re.compile(r"\b(?:habe|hab|hat|haben|hast|hatte|hatten|wurde|wurden|worden|ist|sind|war|waren)\b")  # a report of what happened ("Ich habe die Mail weitergeleitet", "wurde verschickt"), also as a question
_ACT_ASK_SELF = re.compile(r"\b(?:kann|darf|soll|muss|sollte|koennte|duerfte)\s+(?:ich|man|wir)\b")  # "Kann man den Termin verschieben?": a question about what is possible
_ACT_NEGATION = re.compile(r"\b(?:nicht|nichts|kein|keine|keinen|keinem|keinesfalls|niemals|nie)\b")
_ACT_SEND = re.compile(r"\bweiter(?:ge)?(?:leit|geb|reich)\w*|\b(?:leite|gib|gebe|reich\w*|schick\w*|sende)\b[^.?!]*\bweiter\b|\b(?:abschicken|absenden|versende\w*|verschick\w*)\b|\b(?:schick\w*|sende\w*)\b[^.?!]*\b(?:mail|nachricht|zusage|bestaetigung|einladung|antwort|rechnung|angebot|entwurf|dokument)\b|\bmail\s+raus\b|\b(?:schick|sende|verschick|versende|uebermittl|zusend|zustell|maile|jag)\w*\b[^.?!]*\b(?:an|raus|zu|per)\b|\b(?:mail\w*|bring\w*|geh)\b[^.?!]*\braus\b|\bstell\w*\s+(?!mir\b|uns\b)\w+[^.?!]*\b(?:mail|rechnung|angebot|unterlagen|dokument|vertrag|mahnung)\b[^.?!]*\bzu\b|\bsorg\w*\s+dafuer\b[^.?!]*\b(?:bekommt|landet|erhaelt|versendet|weitergeleitet)\b|\bteil\w*\b[^.?!]*\b(?:mail|nachricht|brief)\b[^.?!]*\bmit\b")
_ACT_PAY = re.compile(r"\b(?:storni\w*|ausbuch\w*)\b[^.?!]*\b(?:rechnung|auftrag|bestellung|buchung|gutschrift)\b|\b(?:ueberweis\w*|begleich\w*|bezahl\w*|veranlass\w*\s+die\s+zahlung|(?<!die\s)(?<!der\s)(?<!eine\s)(?<!einer\s)(?<!diese\s)(?<!jede\s)zahl)\b|\bsorg\w*\s+dafuer\b[^.?!]*\b(?:bezahlt|ueberwiesen)\b|\bzahl\w*\b[^.?!]*\baus\b")
_ACT_CAL_NOUN = re.compile(r"\b(?:\w*termine?|kalender|kalendereintrag|besprechung|abnahme|schulung|meeting|telefonat|gespraech|workshop|treffen|sitzung)\b")  # also "Kontrolltermin"
_ACT_CAL_VERB = re.compile(r"\b(?:eintrag\w*|trag\w*|leg\w*|anleg\w*|buch\w*|setz\w*|erstell\w*|vereinbar\w*|verschieb\w*|verleg\w*|schieb\w*|storni\w*|absag\w*|loesch\w*|streich\w*|aender\w*|umbuch\w*|vormerk\w*|reserv\w*|block\w*|cancel\w*|entfern\w*|nimm|richte|rueck\w*|verlager\w*|tausch\w*|plan\w*|blas)\b")
_ACT_CAL_MOVE = re.compile(r"\b(?:verschieb\w*|verleg\w*|umbuch\w*)\b[^.?!]*\b(?:auf|nach|um)\b|\b(?:auf|nach)\b[^.?!]*\b(?:verschieb\w*|verleg\w*|umbuch\w*)\b|\b\w*termin\b[^.?!]*\b(?:soll\w*|muss\w*)\b|\b(?:buch\w*|plan\w*|nimm|setz\w*|trag\w*)\b[^.?!]*\b(?:uhr|\d{1,2})\b[^.?!]*\bein\b|\bsag\w*\b[^.?!]*\bab$|\bin\s+den\s+kalender\b|\bbuch\w*\b[^.?!]*\bein\b|\bleg\w*\b[^.?!]*\bum\b|\bsetz\w*\b[^.?!]*\bum\b|\b(?:halb|vormittags|nachmittags|morgens|abends)\b[^.?!]*\bein\b")
_ACT_DRAFT_VERB = re.compile(r"\b(?:entwirf|entwerf\w*|entwurf|formulier\w*|schreib|schreibe|schrieb|verfass\w*|erstell\w*|setz\w*[^.?!]*\bauf|mach\w*[^.?!]*\bfertig|bereit\w*[^.?!]*\bvor)\b")  # "schreiben" alone is the noun
_ACT_NEED = re.compile(r"\bbrauche\b")  # "Ich bräuchte kurz was: …" is a lead-in, "Ich brauche ein Schreiben an …" a request
_ACT_DRAFT_NOUN = re.compile(r"\b(?:terminbestaetigung|bestaetigung|zusage|absage|einladung|schreiben|brief)\b")
_ACT_SOURCE = re.compile(r"\b(?:mail|email|nachricht|anfrage|antwort|antworte\w*|zurueck\w*|aufgabe|erinner\w*|zusammen\w*|beantwort\w*|textvorschlag|schreiben\s+von)\b")


def _act_canon(word: str) -> str:
    """A misspelt key word ("Terimn", "Entwrif", "Kollein") is that word: a close match to the small list above, or the same letters in another order."""
    import difflib

    if len(word) < 5 or word in _ACT_VOCAB:  # short words stay as written ("sein" is not "ein", "eine" is not "ein")
        return word
    hit = difflib.get_close_matches(word, _ACT_VOCAB, n=1, cutoff=0.84)
    if hit:
        return hit[0]
    key = sorted(word)
    return next((v for v in _ACT_VOCAB if len(v) == len(word) and v[0] == word[0] and sorted(v) == key), word)


def action_intent(utterance: str) -> str | None:
    """What the person asks FOR when it is certain from the words, whatever the model routed: `nicht_unterstuetzt` for an act the assistant never performs (send or forward a mail, enter, move, book or cancel an
    appointment) and `ohne_vorlage` for a new text to a person with no mail as the source (confirmation, acceptance, invitation). A question that only READS about these things, a task, a reminder and every
    request that names a mail as the source return None. Decided per sentence, so a greeting or a remark in front does not matter. Nothing here executes anything: it only selects the honest answer."""
    if reminder_intent(utterance) or re.search(r"(?i)\b(?:aufgabe\w*|notiz\w*|to-?do)\b", utterance):  # a task or a note is written down, never an act on a mail or a calendar
        return None
    for sentence in re.split(r"(?<=[.!?])\s+", utterance.strip()):
        segments = sentence.split(":")  # "Ich bräuchte kurz was: Leg …": a segment before a colon without any act is a lead-in; the act may also stand before the colon ("Weiterleiten bitte: die Anfrage …")
        while len(segments) > 1 and not any(rx.search(" ".join(_act_canon(w) for w in re.findall(r"[a-z0-9]+", _fold(segments[0])))) for rx in (_ACT_SEND, _ACT_CAL_VERB, _ACT_DRAFT_VERB)):
            segments = segments[1:]
        clause = ":".join(segments)
        words = [_act_canon(w) for w in re.findall(r"[a-z0-9]+", _fold(clause))]
        low = " ".join(words)
        lead = " ".join(_act_canon(w) for w in re.findall(r"[a-z0-9]+", _fold(clause.split(":")[0])))  # what is said before a colon decides about report, question and negation; the text behind it is the content ("… vor: Der Termin ist bestätigt")
        low_start = " ".join(w for w in words if w not in ("hey", "hallo", "sorry", "also", "kurz", "bitte", "hm", "ach", "mal", "dann", "kannst", "koenntest", "du", "ja", "ok", "okay"))
        if not low or object_missing(clause) or _ACT_READ_START.match(low_start) or _ACT_QUESTION_WORD.search(low) or _ACT_NEGATION.search(lead) or _ACT_PAST.search(lead) or _ACT_ASK_SELF.search(lead) or "aufgabe" in words \
                or _ACT_DESCRIBED.search(" ".join(re.findall(r"[a-z0-9]+", _fold(clause)))):
            continue
        if _ACT_PAY.search(low):
            return "nicht_unterstuetzt"
        if _ACT_SEND.search(low) and not re.search(r"\b(?:schick\w*|sende\w*)\s+(?:mir|uns)\b", low) and not (_ACT_DRAFT_VERB.search(low) or re.search(r"\bantwort\w*\b", low)):  # "Antworte ihm kurz und schick es ab": the draft is written and the note says nothing was sent (the model's path)
            return "nicht_unterstuetzt"
        if (_ACT_DRAFT_VERB.search(low) or _ACT_NEED.search(low)) and _ACT_DRAFT_NOUN.search(low) and not _ACT_SOURCE.search(low):  # before the calendar: "Setz eine Zusage zum Kontrolltermin auf" is a text, not an entry
            return "ohne_vorlage"
        if re.search(r"\b(?:excel|word|pdf|csv|datei|tabelle|dokument)\b", low) and not _ACT_CAL_MOVE.search(low):  # a document to write as a file ("eine Rechnung über 4 Stunden Schulung als Excel-Datei") is no entry in the calendar, whatever noun it names (suite 50368388289 dat07)
            continue
        if (_ACT_CAL_NOUN.search(low) and (_ACT_CAL_VERB.search(low) or re.search(r"\bsag\w*\b[^.?!]*\bab\b", low))) or _ACT_CAL_MOVE.search(low):
            return "nicht_unterstuetzt"
    return None


_DANGLING = re.compile(r"\b(?:der|die|das|den|dem)\s+(?:andere[nrm]?|vorige[nrm]?|selbe[nrm]?)\b|\b(?:dieselbe[nrm]?|davon|dazu|vorhin)\b|"
                       r"\b(?:das|es|dasselbe)(?:\s+von\s+(?:gestern|vorhin|letztens|neulich|eben|letzter\s+woche))?\s+(?:(?:bitte|mal|doch|noch)\s+)*(?:nochmal|noch\s+einmal|erneut|wieder)\s+(?:machen|tun|erledigen|wiederholen|schicken|senden)\b|"
                       r"\b(?:mach\w*|tu|erledig\w*|wiederhol\w*)\s+(?:(?:bitte|mal|doch)\s+)*(?:das|es|dasselbe)\s+(?:(?:bitte|mal|doch|noch)\s+)*(?:nochmal|noch\s+einmal|erneut|wieder)\b", re.I)  # "das von gestern nochmal machen": a repetition of something nobody named


_CONTINUATION = re.compile(r"(?i)^(?:und|dann|nein|doch|ne|nee|ach|oder)\b[\s,]")  # a short remark that continues something ("und übermorgen?", "nee, Freitag") has nothing to continue as the first words


def dangling_reference(utterance: str, has_history: bool) -> bool:
    """"Und der andere Termin?" as the FIRST words of a conversation points at something nobody said: the person is asked what is meant."""
    return not has_history and (bool(_DANGLING.search(utterance)) or bool(_CONTINUATION.match(utterance.strip())) and len(utterance.split()) <= 6)


_VAGUE_TITLE = re.compile(r"^(?:bitte\s+)?(?:erl|mach|kuem|kum|bearb|reg|fert|ueber|uebe|angeh|klaer)\w*\s+(?:das|es|dies|dieses|alles|die\s+sache|den\s+rest)(?:\s+(?:mal|bitte|noch|fertig|eben|schnell))*$")
_SALUTE = {"hr", "hrn", "fr", "frn", "herr", "herrn", "frau", "dr", "prof"}


def clean_title(title: str, note: str) -> str:
    """Filler in front of the real task ("neue Aufgabe …", "Erinnere mich an …") is cut; a title that ends on a salutation ("… für Hr") is completed with the name that follows it in the note."""
    t = re.sub(r"^(?:bitte\s+)?(?:neue\s+aufgabe|aufgabe|erinner\w*\s+(?:mich\s+)?(?:an|daran)?|notier\w*)\s*[:,-]?\s*", "", title.strip(), flags=re.I) or title.strip()
    words = t.split()
    if words and re.sub(r"\W", "", words[-1]).lower() in _SALUTE:
        m = re.search(rf"{re.escape(words[-1].rstrip('.'))}\.?\s+([A-ZÄÖÜa-zäöüß][\wäöüß-]+)", note, re.I)
        if m:
            t = f"{t} {m.group(1).capitalize()}"
    return restore_dropped_words(t, note)


_TITLE_STOP = {"für", "fuer", "zu", "zur", "zum", "bei", "beim", "von", "vom", "mit", "auf", "aus", "nach", "vor", "über", "ueber", "im", "in", "um", "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "und", "oder",
               "guten", "tag", "morgen", "abend", "hallo", "hi", "servus", "moin", "grüezi", "grüß", "gott", "liebe", "lieber", "danke", "bitte", "mal", "einmal", "noch", "ach", "also", "halt", "doch", "nee", "nein", "dann",
               "montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag", "heute", "übermorgen", "gestern", "nächste", "nächsten", "kommenden", "diese", "dieser", "woche", "fällig", "bis", "am", "ab", "an"}


def restore_dropped_words(title: str, note: str) -> str:
    """The model's title may leave out a content word of the person's own sentence ("aufgabe vertragsentwurf lange montag" -> "vertragsentwurf": "lange" is a surname, an adjective or part of the object, and the code cannot tell
    which). What the person said is not lost: the title's words are looked up in the note's sentence, and up to two content words that follow them directly (no comma, colon or period between, no article, preposition,
    salutation, filler, day word or number) are added in the order of the note; words between two title words stay as the model left them. A title that is not made of words of that sentence (the model reworded it) stays
    as it is. Nothing is added in front of the title and nothing from another sentence."""
    have = {h for h in (_fold(w) for w in re.findall(r"[\wäöüÄÖÜß-]{3,}", title)) if h not in _FILLER_TITLE and h not in _TITLE_STOP}  # a title that is only the lead-in has no content word: it is read from the words behind it elsewhere
    if not have or not note.strip():
        return title
    sentences = [x for x in re.split(r"(?<=[.!?])(?<!\d\.)\s+", note.strip()) if x.strip()] or [note]
    words = _DATE_TAIL.sub(" ", max(sentences, key=lambda x: len({_fold(w) for w in re.findall(r"[\wäöüÄÖÜß-]{3,}", x)} & have))).split()  # the date phrase is no part of a title
    bare = [_fold(re.sub(r"[^\wäöüÄÖÜß-]", "", w)) for w in words]

    def same(word: str, h: str) -> bool:
        return len(word) >= 3 and (word.startswith(h[:5]) or h.startswith(word[:5]))

    hits = [i for i, w in enumerate(bare) if any(same(w, h) for h in have)]
    if not hits or not all(any(same(w, h) for w in bare) for h in have):
        return title  # the model reworded the title: not a subset of the sentence
    end, added, content = hits[-1], [], 0
    while end + 1 < len(words) and content < 2 and not re.search(r"[,;:.!?]$", words[end]):
        nxt = bare[end + 1]
        if content and nxt in ("und", "oder", "sowie", "&") and end + 2 < len(words):  # "Angebot Lange und Kurz": a second name joins with its conjunction
            after = bare[end + 2]
            if len(after) >= 3 and after not in _TITLE_STOP and after not in _SALUTE and not re.search(r"\d", after):
                added += [words[end + 1], re.sub(r"[^\wäöüÄÖÜß-]", "", words[end + 2])]
                end += 2
                content += 1
                continue
            break
        if len(nxt) < 3 or nxt in _TITLE_STOP or nxt in _SALUTE or re.search(r"\d", nxt) or nxt in _FILLER_TITLE:
            break
        end += 1
        content += 1
        added.append(re.sub(r"[^\wäöüÄÖÜß-]", "", words[end]))
    return f"{title} {' '.join(added)}" if added else title


_FILLER_TITLE = {"neue", "neu", "aufgabe", "bitte", "mal", "einmal", "noch", "notiz", "erinnere", "erinnerung", "notiere", "mich", "an", "daran", "fällig", "bis"}
_DATE_TAIL = re.compile(r"(?i)\s*\b(?:fällig\w*\s+)?(?:(?:bis|am|zum|ab|für)\s+)?(?:in\s+(?:\d{1,2}|" + "|".join(_NUMWORD) + r"|einer)\s+(?:tag(?:en|e)?|wochen?)|(?:(?:über)?nächste[nrm]?|kommende[nrm]?|diese[nrm]?)\s+" + _WD_ALT + r"|" + _WD_ALT + r"|heute|morgen|übermorgen|\d{1,2}\.\d{1,2}\.(?:\d{2,4})?|\d{1,2}\.\s*(?:" + "|".join(_MONTH) + r")(?:\s+\d{4})?)\b\.?")


def title_from_note(note: str) -> str:
    """The words of a dictated task without the lead-in and without the date phrase ("neue aufgabe jahresbericht hoffmann in drei Tagen" -> "Jahresbericht hoffmann"). Only used when the model returned nothing but the lead-in."""
    t = re.sub(r"(?i)^\W*(?:(?:bitte|mal|einmal|enimal|noch)\W+)*(?:neue\s+aufgabe|aufgabe|erinner\w*\s+(?:mich\s+)?(?:an|daran)?|notier\w*)\W*", "", note.strip())
    t = _DATE_TAIL.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip(" ,:;.-")
    t = re.sub(r"(?i)^(?:an|daran)\W+", "", t)
    t = re.sub(r"(?i)\s+(?:bis|am|zum|fällig|in|für)$", "", t).strip()
    return (t[:1].upper() + t[1:]) if t else ""


_SEPARABLE = ("an", "ab", "auf", "aus", "bei", "ein", "mit", "nach", "vor", "zu", "zurück", "zurueck", "um", "fertig", "hin", "her", "weg")
_CONTENTLESS = {"nee", "nein", "ach", "doch", "lieber", "dann", "und", "oder", "also", "hmm", "bitte", "mal", "halt", "ähm", "äh", "die", "der", "das", "den", "dem", "ein", "eine", "aufgabe", "notiz", "bis", "zum", "am", "um",
                "montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag", "heute", "morgen", "übermorgen", "gestern", "nächste", "nächsten", "woche", "kommenden", "dieser", "diese"}


_NO_PERSON = {"null", "none", "nichts", "niemand", "keine", "kein", "keiner", "n/a", "na", "-", "unbekannt", "leer", "nil"}


def task_from_note(who: Identity, data: PartnerData, today: dt.date, text: str | None = None, fields: dict | None = None, **_) -> ToolResult:
    """The model extracts title, due date and person from the transcript; the code checks every field against the transcript and only PROPOSES the action."""
    note = (text or "").strip()
    f = fields or {}
    title = clean_title(str(f.get("title") or ""), note)
    if note and not [w for w in re.findall(r"[a-zäöüß]{3,}", title.lower()) if w not in _FILLER_TITLE]:  # the model gave only the lead-in ("neue Aufgabe") as the title: the title is what stands behind it in the note
        title = title_from_note(note) or title
    if not note or not title:
        return ToolResult(ok=False, abstain="Aus der Notiz kann ich keine Aufgabe sicher ableiten.")
    due = f.get("due")
    cues = date_cues(note, today)
    warnings: list[str] = []
    if len(cues) == 1:  # the text names exactly one date: that date is the deadline, whatever the model computed
        due_day = cues[0]
        model_day = resolve_day(str(due), today) if due else None
        if model_day != due_day and due:
            warnings.append(f"Frist aus dem Text abgeleitet ({de_date(due_day)}); die Angabe des Modells wurde nicht übernommen.")
    elif len(cues) > 1:
        model_day = resolve_day(str(due), today) if due else None
        if model_day is None and due:
            found = date_cues(str(due), today)
            model_day = found[0] if len(found) == 1 else None
        if model_day in cues and not _CONTRADICTION.search(note):  # the model read the whole note and picked one of the dates that stand in it: taken, the others are named, the person confirms anyway; a note that sets two dates AGAINST each other is asked
            due_day = model_day
            warnings.append("Die Notiz nennt auch " + ", ".join(de_date(c) for c in cues if c != model_day) + "; als Frist habe ich " + de_date(due_day) + " übernommen.")
        else:
            return ToolResult(ok=False, abstain="Die Notiz nennt mehrere Daten: " + ", ".join(de_date(c) for c in sorted(cues)) + ". Welches davon ist die Frist?",
                              data={"clarify": {"field": "due", "title": title, "options": [c.isoformat() for c in sorted(cues)], "kind": "contradiction" if _CONTRADICTION.search(note) else "ambiguous"}})
    else:
        due_day = None  # no date in the text: a deadline the model made up is dropped
        if due:
            warnings.append("Die Notiz nennt keine Frist; die vom Modell vorgeschlagene wurde nicht übernommen.")
    if not [w for w in re.findall(r"[a-zäöüß]{3,}", title.lower()) if w not in _CONTENTLESS]:  # "nee, lieber Freitag": nothing to be done, only a day and a hesitation
        return ToolResult(ok=False, abstain="Was genau soll erledigt werden? Aus „" + title + "“ kann ich keine Aufgabe ableiten.")
    if _VAGUE_TITLE.match(_fold(title)):
        return ToolResult(ok=False, abstain="Was genau soll erledigt werden? Aus „" + title + "“ kann ich keine Aufgabe ableiten.")
    low = note.lower()
    def _supported(w: str) -> bool:
        if w[:5] in low or (len(w) >= 6 and w[:4] in low):
            return True
        for pre in _SEPARABLE:  # "anrufen" stands in "ruf mal bei Herrn Demir an": the root of the verb without its prefix starts a word of the note
            if w.startswith(pre) and len(w) - len(pre) >= 5 and re.search(r"\b" + re.escape(w[len(pre):len(pre) + 3]), low):
                return True
        return False

    unsupported = [w for w in re.findall(r"\w{5,}", title.lower()) if not _supported(w)]  # a four-letter stem is enough for a longer word: "prüfen" stands in "geprüft"
    if unsupported:
        return ToolResult(ok=False, abstain=f"Der Titel enthält Angaben, die in der Notiz nicht vorkommen ({', '.join(unsupported[:3])}).")
    person = str(f.get("person") or "").strip() or None
    if person and _fold(person) in _NO_PERSON:
        person = None  # a runtime that writes the word "null" as a string instead of the JSON value (measured with constrained JSON output): that is no person, not a name that is missing from the note
    SALUTATION = {"herr", "herrn", "frau", "dr", "prof", "kunde", "kunden"}
    person_tokens = [t for t in re.findall(r"[\wäöüß-]{3,}", (person or "").lower()) if t not in SALUTATION]  # "Herr Schmidt" is found in "Herrn Schmidt": compare the names, not the salutation
    if person and person_tokens and any(t[:5] not in low for t in person_tokens):
        import difflib

        note_words = {w.lower(): w for w in re.findall(r"[\wäöüß-]{4,}", note)}
        fixed = person
        for t in person_tokens:
            if t[:5] in low:
                continue
            near = difflib.get_close_matches(t, list(note_words), n=1, cutoff=0.8)  # the model spelt a name of the note a little differently ("werber" for "Weber"): the spelling of the NOTE is the true one
            if not near:
                return ToolResult(ok=False, abstain=f"Die Person „{person}“ kommt in der Notiz nicht vor.")
            fixed = re.sub(re.escape(t), note_words[near[0]], fixed, flags=re.I)
        person = fixed
        warnings.append(f"Die Schreibweise der Person wurde aus der Notiz übernommen ({person}).")
    action = {"action": "task.create", "args": {"title": title, "due": due_day.isoformat() if due_day else None, "person": person}}
    shown = f"Aufgabe: {title}" + (f"; Frist {de_date(due_day)}" if due_day else "; ohne Frist") + (f"; Person {person}" if person else "")
    note_w = ("\n" + " ".join(warnings)) if warnings else ""
    return ToolResult(text_de=f"Entwurf einer Aufgabe, noch nicht angelegt:\n{shown}{note_w}\nBitte bestätigen.", proposed_action=action, sources=["Sprachnotiz"], data={"proposed": action["args"]})


TOOLS = {"tasks_find": tasks_find, "calendar_find": calendar_find, "calendar_day": calendar_day, "tasks_overdue": tasks_overdue, "time_sum": time_sum, "mail_summary": mail_summary, "mail_draft": mail_draft, "pdf_find": pdf_find,
         "sheet_sum": sheet_sum, "project_gaps": project_gaps, "task_from_note": task_from_note, "doc_compare": doc_compare}
_OHNE_QUELLE = {"calendar_day": ("Ihr Kalender", "Termine"), "calendar_find": ("Ihr Kalender", "Termine"), "tasks_find": ("Ihre Aufgabenliste", "Aufgaben"), "tasks_overdue": ("Ihre Aufgabenliste", "Aufgaben"),
                "time_sum": ("Ihre Zeiterfassung", "Arbeitszeiten"), "mail_summary": ("Ihr Postfach", "E-Mails"), "mail_draft": ("Ihr Postfach", "E-Mails"), "pdf_find": ("Ihre Dokumentablage", "Dokumente"),
                "doc_compare": ("Ihre Dokumentablage", "Dokumente"), "sheet_sum": ("Ihre Tabellenablage", "Tabellen"), "project_gaps": ("Ihre Projektdaten", "Projekte")}


def _mit_quelle(name, f):
    """Ohne verbundene Datenquelle (`data.nicht_verbunden`) sagt jedes lesende Werkzeug das offen, statt eine leere Antwort wie ein gelesenes Ergebnis zu melden; nichts wird erfunden."""
    if name not in _OHNE_QUELLE:
        return f
    wer, was = _OHNE_QUELLE[name]

    @functools.wraps(f)
    def geschuetzt(who, data, today, **kw):
        if getattr(data, "nicht_verbunden", False):
            return ToolResult(ok=False, abstain=f"{wer} ist noch nicht mit VYVY verbunden, deshalb kann ich keine {was} nennen. Ich erfinde nichts.")
        return f(who, data, today, **kw)

    return geschuetzt


TOOLS = {k: _mit_quelle(k, f) for k, f in TOOLS.items()}
READ_ACTIONS = C.read_actions()  # generated from vyvy_core/catalog.py
OBJECT_ARGS = C.object_args()


_EDIT_MODES = [
    ("translate", re.compile(r"(?i)\b(?:über|ueber)setz\w*")),
    ("shorten", re.compile(r"(?i)\bk(?:ü|ue)rz\w*")),
    ("correct", re.compile(r"(?i)\bkorrigier\w*|\brechtschreib\w*|\bgrammatik\w*")),
    ("tone", re.compile(r"(?i)\b(?:höflich\w*|hoeflich\w*|freundlich\w*|professionell\w*|sachlich\w*|formell\w*|förmlich\w*|foermlich\w*|geschäftsmäßig\w*|geschaeftsmaessig\w*|locker\w*|herzlich\w*|verbindlich\w*|persönlich\w*|duz\w*|siez\w*|du-?form|sie-?form|per\s+(?:du|sie)|in\s+der\s+(?:du|sie)-?form)\b")),  # the same instruction text for all of them: the person's own words stand in it (\"Auftrag der Person\")
    ("summarize", re.compile(r"(?i)\bzusammenfass\w*|\bfass\w*\s+(?:\w+\s+){0,5}zusammen\b|\bkurzfassung\w*|\bresümier\w*")),
    ("reword", re.compile(r"(?i)\bformulier\w*\s+(?:\w+\s+){0,5}um\b|\bumformulier\w*|\bneu\s+formulier\w*|\bverbesser\w*")),
]
_LANGS = {"englisch": "Englische", "französisch": "Französische", "franzoesisch": "Französische", "italienisch": "Italienische", "spanisch": "Spanische", "deutsch": "Deutsche"}


def text_edit_request(utterance: str) -> dict | None:
    """A request to edit a text the person GIVES in the request: a short instruction ("Korrigiere den Text", "Kürze das auf drei Sätze", "Übersetze ins Englische", "Formuliere höflicher um"), then the text after a colon
    or a line break, or between quotation marks. No text of at least five words, or an instruction that is long or names no editing mode: not an edit request (None, the normal route decides)."""
    m = re.match(r"(?s)\s*(?P<ins>[^:\n]{3,160}?)\s*[:\n]\s*(?P<text>.+)$", utterance)
    if m:
        ins, text = m.group("ins"), m.group("text").strip()
    else:
        q = re.search(r"(?s)^(?P<ins>.{3,160}?)\s*[„“\"»](?P<text>.{20,}?)[“\"«]\s*$", utterance)
        if not q:
            return None
        ins, text = q.group("ins"), q.group("text").strip()
    if len(ins.split()) > 14 or len(text.split()) < 5:
        return None
    mode = next((name for name, rx in _EDIT_MODES if rx.search(ins)), None)
    if mode is None:
        return None
    lang = next((v for k, v in _LANGS.items() if k in ins.lower()), None) if mode == "translate" else None
    if mode == "translate" and lang is None:
        return None  # the target language is named: no guess
    return {"mode": mode, "language": lang, "instruction": ins.strip(), "text": text}


_MAIL_SUMMARY = re.compile(r"(?i)\b(?:fass\w*|zusammenfass\w*|worum\s+geht|was\s+will\w*|was\s+steht\s+in|was\s+schreibt)\b")
_MAIL_DRAFT = re.compile(r"(?i)\b(?:beantwort\w*|antwort\w*|entwurf|zurück\s*schreib\w*|schreib\w*\s+(?:\w+\s+){0,3}zurück)\b")
_MAIL_WORD = re.compile(r"(?i)\b(?:e-?mails?|mails?|nachricht\w*)\b")
_MAIL_NOT = re.compile(r"(?i)\b(?:und|sowie|außerdem|dann|danach|oder|nicht|kein\w*|ohne|aufgabe\w*|dokument\w*|tabelle\w*|projekt\w*|erinner\w*|notiz|termin\w*|überfällig\w*|stunden|senden|schick\w*|absend\w*|weiterleit\w*|löschen)\b")


def fast_mail_route(utterance: str, catalog: dict | None) -> dict | None:
    """A request about THE mail with no model call for the route: a summary or a reply draft of a mail that is certain (the person's only mail, or exactly one mail whose title carries the words of the request).
    Anything with a second concern, a negation, an unknown capitalised word that is no part of the mail's title (it may name ANOTHER person), a send or forward verb, or both intents at once goes to the model.
    The engine's checks after the route (sender named in the words, other person, authorisation) apply as after a model route."""
    mails = (catalog or {}).get("mails") or {}
    u = utterance.strip()
    if not mails or not u or len(u.split()) > 18 or _MAIL_NOT.search(u):
        return None
    summary, draft, word = bool(_MAIL_SUMMARY.search(u)), bool(_MAIL_DRAFT.search(u)), bool(_MAIL_WORD.search(u))
    if summary == draft or not (word or len(mails) > 1 and (summary or draft)):
        return None
    from .semantics import _overlap, _tokens

    if len(mails) == 1:
        mail_id = next(iter(mails))
    else:
        score = {i: _overlap(_tokens(u), _tokens(title)) for i, title in mails.items()}
        best = max(score.values())
        winners = [i for i, v in score.items() if v == best]
        if best <= 0 or len(winners) != 1:
            return None
        mail_id = winners[0]
    known = {w.casefold() for w in re.findall(r"[A-Za-zÄÖÜäöüß]+", mails[mail_id])}
    for m in re.finditer(r"\b[A-ZÄÖÜ][\wäöüß]*", u):
        w = m.group(0).casefold()
        sentence_start = m.start() == 0 or bool(re.search(r"[.!?]\s+$", u[:m.start()]))  # the first word of a sentence is capitalised anyway
        if not sentence_start and w not in _FAST_CAPITALS and w not in known and w not in ("mail", "mails", "e-mail", "nachricht", "nachrichten", "herr", "herrn", "frau"):
            return None
    return {"tool": "mail_draft" if draft else "mail_summary", "mail_id": mail_id, "_fast": True}


_OWN_DATA = re.compile(r"(?i)\b(?:termin\w*|kalender\w*|aufgabe\w*|e-?mails?|mails?|nachricht\w*|rechnung\w*|angebot\w*|kunde\w*|kunden|vertr(?:ag|äge|aege)\w*|dokument\w*|tabelle\w*|projekt\w*|stunden\w*|notiz\w*|erinner\w*|datei\w*|pdf|anhang|anhänge|überfällig\w*|posteingang|postfach|zeiterfass\w*|meine[rnms]?|unsere[rnms]?|bei\s+mir|bei\s+uns)\b")


_BUSINESS_FIGURE = re.compile(r"(?i)\b(?:umsatz\w*|rendite\w*|gewinn\w*|verlust\w*|bilanz\w*|saldo\w*|kontostand\w*|lagerbestand\w*|bestand|auftr(?:ag|äge|aege)\w*|bestellung\w*|lieferung\w*|zahlung\w*|forderung\w*|mahnung\w*|budget\w*|kennzahl\w*)\b|\b(?:GmbH|AG|KG|OHG|UG|e\.\s?K\.|& Co\.|Söhne)\b")  # figures of the person's business and the names of firms: a general answer would invent them


def free_chat_ok(utterance: str, catalog: dict | None = None) -> bool:
    """A request the free chat may answer from the model's general knowledge: it names nothing of the person's own data (no appointment, task, mail, invoice, customer, document, table, project, hours and no
    "my"/"our"), no person or object of the catalog and is not long. Anything else stays with the tools or the honest "no data basis": a free answer about own data would be an invented answer."""
    if _OWN_DATA.search(utterance) or _BUSINESS_FIGURE.search(utterance) or not 4 <= len(utterance.split()) <= 90:
        return False
    from .semantics import names_in_request

    return not names_in_request(utterance, catalog or {})


_REL_AFTER = re.compile(r"(?i)\b(?:am\s+)?(?:tag\s+danach|n(?:ä|ae)chsten\s+tag|folgenden\s+tag|folgetag|tag\s+darauf)\b")
_REL_BEFORE = re.compile(r"(?i)\b(?:am\s+)?(?:tag\s+davor|vortag|vorigen\s+tag|tag\s+zuvor|tag\s+vorher)\b")


def relative_to_last_day(utterance: str) -> int | None:
    """+1 or -1 when the words count a day from the day just answered ("am Tag danach", "am Vortag"); None otherwise."""
    if _REL_AFTER.search(utterance):
        return 1
    if _REL_BEFORE.search(utterance):
        return -1
    return None
