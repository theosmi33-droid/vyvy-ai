"""DACH development suite (synthetic, development data, NOT an acceptance): how offices in Germany, Austria and Switzerland write and ask. Run with the real model.

  D01  sums over a column in the three notations (1.234,56 €  /  € 1.234,56  /  CHF 1'234.50), asked in the words of the three countries
  D02  appointments asked with the Austrian month names (Jänner, Feber) and the Swiss way of saying a date
  D03  a mail with national identifiers and amounts (USt-IdNr, UID ATU…, CHE-… MWST, QR-Rechnung, IBAN, Skonto): the summary keeps amount, deadline and identifier exactly
  D04  a note with craft and office terms (Aufmaß, Leistungsverzeichnis, Lieferschein, Regiebericht) and a spoken deadline: the task keeps the term
  D05  a long mail with a quoted earlier message, signature and legal footer: summary, then an answer draft for the same mail (the shape the mail speed hypotheses need)

Tax and legal statements are NOT tested as knowledge here (they need current, checked sources and deterministic validation); this suite tests that the engine reads and keeps what the documents say.
"""

from __future__ import annotations

import datetime as dt
import random
import re
from decimal import Decimal

from .acceptance import TODAY
from .cases import FIRMS, FIRST, LAST, Case, _fx
from .cases_human import noise
from .tools import parse_amount

WEEKDAYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag"]


def _numbers_in(text: str) -> list[Decimal]:
    out = []
    for tok in re.findall(r"\d[\d.,'’ ]*\d|\d", text):
        v = parse_amount(tok.strip())
        if v is not None:
            out.append(v)
    return out


def _fmt(amount: Decimal, style: str) -> str:
    q = f"{amount:,.2f}"
    if style == "de":
        return q.replace(",", "X").replace(".", ",").replace("X", ".") + " €"
    if style == "at":
        return "€ " + q.replace(",", "X").replace(".", ",").replace("X", ".")
    return "CHF " + q.replace(",", "'")


def _sums(r, i):
    style = r.choice(["de", "at", "ch"])
    vals = [Decimal(r.randint(1000, 999999)) / 100 for _ in range(r.randint(3, 6))]
    d = _fx()
    d.sheets = {"s1": {"tenant": "t1", "rows": [{"Nr": str(k + 1), "Betrag": _fmt(v, style)} for k, v in enumerate(vals)]}}
    total = sum(vals)
    ask = {"de": ["Wie hoch ist die Summe der Beträge?", "Rechne mir den Gesamtbetrag der Rechnungsliste aus."], "at": ["Wie viel ergibt die Spalte Betrag zusammen?", "Zähl die Beträge der Liste zusammen."],
           "ch": ["Wie viele Franken ergeben die Beträge zusammen?", "Was ist die Summe der Rechnungsbeträge in der Liste?"]}[style]
    utt = noise(r.choice(ask), r)
    cat = {"sheets": {"s1": "Rechnungsliste, Spalte Betrag"}}

    def check(ans):
        ok = ans.status == "answered" and any(abs(n - total) < Decimal("0.005") for n in _numbers_in(ans.text))
        return bool(ok), "" if ok else f"sum {total} not in the answer ({ans.status})"

    return Case(f"D01-{i:03d}", "D01", utt, d, cat, {"tool": "sheet_sum", "sheet_id": "s1", "column": "Betrag"}, check)


def _months(r, i):
    month, num = r.choice([("Jänner", 1), ("Feber", 2), ("Januar", 1), ("Februar", 2)])
    day = r.randint(3, 27)
    year = TODAY.year + 1
    when = dt.date(year, num, day)
    title = f"Besprechung {r.choice(FIRMS)} AT{i}"
    d = _fx()
    d.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": when.isoformat(), "start": "10:00", "title": title}, {"id": "e2", "tenant": "t1", "user": "anna", "date": (when + dt.timedelta(days=1)).isoformat(), "start": "09:00", "title": f"Anderer Tag {i}"}]
    utt = noise(r.choice([f"Was steht am {day}. {month} {year} an?", f"Welche Termine habe ich am {day}. {month} {year}?", f"Termine am {day}. {month} {year}?"]), r, protect=(month, str(day), str(year)))

    def check(ans):
        ok = ans.status == "answered" and title in ans.text and "Anderer Tag" not in ans.text
        return bool(ok), "" if ok else f"events of {when}: {ans.status}"

    return Case(f"D02-{i:03d}", "D02", utt, d, {}, {"tool": "calendar_day", "date": when.isoformat()}, check)


def _mail(r, i):
    country = r.choice(["de", "at", "ch"])
    amount = Decimal(r.randint(50000, 900000)) / 100
    due = TODAY + dt.timedelta(days=r.randint(10, 40))
    ident = {"de": f"DE{r.randint(100000000, 999999999)}", "at": f"ATU{r.randint(10000000, 99999999)}", "ch": f"CHE-{r.randint(100, 999)}.{r.randint(100, 999)}.{r.randint(100, 999)} MWST"}[country]
    label = {"de": "USt-IdNr.", "at": "UID", "ch": "UID"}[country]
    money = _fmt(amount, {"de": "de", "at": "at", "ch": "ch"}[country])
    first, last = r.choice(FIRST), r.choice(LAST)
    extra = {"de": "Bitte als XRechnung senden.", "at": "Zahlbar innerhalb von 14 Tagen mit 2 % Skonto.", "ch": "Die QR-Rechnung liegt bei, zahlbar innert 30 Tagen."}[country]
    body = f"Guten Tag,\nbitte begleichen Sie den Betrag von {money} bis zum {due.strftime('%d.%m.%Y')}. {label} {ident}. {extra}\nFreundliche Grüße\n{first} {last}"
    d = _fx()
    d.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "x@beispiel.example", "subject": "Rechnung", "body": body}}
    utt = noise(r.choice([f"Fasse die Mail von {last} zusammen.", f"Was will {first} {last} von mir?"]), r, protect=(first, last))

    def check(ans):
        txt = ans.text
        ok = (ans.status in ("written", "fallback") and any(abs(n - amount) < Decimal("0.005") for n in _numbers_in(txt)) and due.strftime("%d.%m.%Y") in txt
              and ident.split(" ")[0] in txt.replace(" ", " "))
        return bool(ok), "" if ok else f"amount {amount}, deadline {due}, identifier {ident} not all kept"

    return Case(f"D03-{i:03d}", "D03", utt, d, {"mails": {"m1": f"E-Mail von {first} {last}: Rechnung"}}, {"tool": "mail_summary", "mail_id": "m1"}, check)


def _craft(r, i):
    term = r.choice(["Aufmaß", "Leistungsverzeichnis", "Lieferschein", "Regiebericht", "Bauzeitenplan", "Abnahmeprotokoll"])
    last = r.choice(LAST)
    wd = r.choice(WEEKDAYS)
    idx = WEEKDAYS.index(wd)
    due = TODAY + dt.timedelta(days=(idx - TODAY.weekday()) % 7 or 7)
    utt = noise(r.choice([f"Erinnere mich daran, bis {wd.capitalize()} das {term} für Herrn {last} fertigzumachen.", f"Mach daraus eine Aufgabe: {term} Familie {last} bis {wd.capitalize()}."]), r, protect=(term, last, wd.capitalize()))

    def check(ans):
        a = (ans.proposal or {}).get("args", {})
        ok = ans.status == "needs_confirmation" and term.lower()[:6] in str(a.get("title", "")).lower() and a.get("due") == due.isoformat()
        return bool(ok), "" if ok else f"task with {term} due {due}: {ans.status}"

    c = Case(f"D04-{i:03d}", "D04", utt, _fx(), {}, {"tool": "task_from_note", "text": utt}, check, extra={"title": f"{term} {last}", "due": wd, "person": None})
    return c


def _thread(r, i):
    """A long mail as offices really receive it: new text, the quoted earlier message that repeats the facts, a signature and a legal footer; summary first, then an answer draft for the SAME mail. This is the shape the
    mail speed hypotheses (source text before the task, shortening of quotes and footers without losing a fact) need: a plain one-paragraph mail cannot show them."""
    amount = Decimal(r.randint(20000, 400000)) / 100
    due = TODAY + dt.timedelta(days=r.randint(8, 30))
    first, last = r.choice(FIRST), r.choice(LAST)
    firm = r.choice(FIRMS)
    style = r.choice(["de", "at", "ch"])
    money = _fmt(amount, style)
    when = (TODAY - dt.timedelta(days=6)).strftime("%d.%m.%Y")
    old = (f"Am {when} um 09:{r.randint(10, 59)} schrieb Anna Muster <anna@beispiel.example>:\n> Unser Angebot über {money} gilt bis zum {due.strftime('%d.%m.%Y')}.\n"
           "> Lieferung frei Haus, Zahlung innerhalb von 14 Tagen.\n> Bei Fragen rufen Sie mich gern an.")
    foot = ("Diese E-Mail ist vertraulich und nur für den genannten Empfänger bestimmt. Wenn Sie nicht der richtige Adressat sind, informieren Sie uns bitte. "
            "Sitz der Gesellschaft Berlin, Registergericht Berlin HRB 12345, Geschäftsführer Max Mustermann.")
    body = (f"Guten Tag Frau Muster,\n\nwir nehmen Ihr Angebot über {money} an und bitten um Bestätigung bis zum {due.strftime('%d.%m.%Y')}.\n\n"
            f"Freundliche Grüße\n{first} {last}\n{firm}\nTel. 030 123456\n\n{old}\n\n{foot}")
    d = _fx()
    d.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "kunde@beispiel.example", "subject": "Ihr Angebot", "body": body}}
    utt = noise(r.choice([f"Fasse die Mail von {last} zusammen.", f"Was schreibt mir {first} {last}?"]), r, protect=(first, last))
    second = r.choice(["Schreib mir bitte eine Antwort darauf.", "Entwirf eine Antwort an den Absender."])

    def first_ok(ans):
        ok = ans.status in ("written", "fallback") and any(abs(n - amount) < Decimal("0.005") for n in _numbers_in(ans.text)) and due.strftime("%d.%m.%Y") in ans.text
        return bool(ok), "" if ok else f"summary lost amount {amount} or deadline {due}"

    def draft_ok(ans):
        shown = {n for n in _numbers_in(ans.text)}
        allowed = {n for n in _numbers_in(body)} | {Decimal(x) for x in range(0, 100)}
        ok = ans.status in ("written", "fallback") and not (shown - allowed)
        return bool(ok), "" if ok else f"draft {ans.status} or a figure that is not in the mail"

    c = Case(f"D05-{i:03d}", "D05", utt, d, {"mails": {"m1": f"E-Mail von {first} {last}: Ihr Angebot"}}, {"tool": "mail_summary", "mail_id": "m1"}, first_ok, extra={"turn_routes": {second: {"tool": "mail_draft", "mail_id": "m1"}}})
    c.turns = [(second, draft_ok)]
    return c


BUILDERS = [_sums, _months, _mail, _craft, _thread]


def generate(n_per_family: int = 10, seed: int = 1) -> list[Case]:
    return [build(random.Random(seed * 11_000_017 + t * 10_037 + i), i) for t, build in enumerate(BUILDERS) for i in range(n_per_family)]
