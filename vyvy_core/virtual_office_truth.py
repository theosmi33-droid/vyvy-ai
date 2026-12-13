"""Reference answers of the Virtual Office, computed in SQL on the exported SQLite file of the world.

This is deliberately NOT the code that is tested: the assistant answers through `vyvy_core/tools.py`, the reference here is a SQL query on `wahrheit/world.db`. Money is integer cents; the German text forms
are made only at the very end (`de_money`, `de_hours`). A reference never reads the view of the assistant and the assistant never sees this module's results.
"""

from __future__ import annotations

import sqlite3


def open_db(raw: bytes) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.deserialize(raw)
    con.row_factory = sqlite3.Row
    return con


def day_events(con, user: str, date: str) -> list[tuple[str, str]]:
    return [(r["start"], r["title"]) for r in con.execute("SELECT start, title FROM events WHERE user=? AND date=? ORDER BY start", (user, date))]


def overdue_tasks(con, user: str, today: str) -> list[str]:
    return [r["title"] for r in con.execute("SELECT title FROM tasks WHERE user=? AND done=0 AND due<? ORDER BY due", (user, today))]


def hours(con, user: str, start: str, end: str) -> float:
    return con.execute("SELECT COALESCE(SUM(hours),0) FROM times WHERE user=? AND date BETWEEN ? AND ?", (user, start, end)).fetchone()[0]


def open_items_cents(con) -> int:
    return con.execute("SELECT COALESCE(SUM(gross-paid),0) FROM invoices WHERE status!='bezahlt'").fetchone()[0]


def invoices_gross_cents(con) -> int:
    return con.execute("SELECT COALESCE(SUM(gross),0) FROM invoices").fetchone()[0]


def valid_notice_months(con, customer: str) -> int:
    return con.execute("SELECT notice_months FROM contracts WHERE customer=? AND valid=1 ORDER BY version DESC LIMIT 1", (customer,)).fetchone()[0]


def contract_versions(con, customer: str) -> list[tuple[int, int, int]]:
    return [(r["version"], r["notice_months"], r["valid"]) for r in con.execute("SELECT version, notice_months, valid FROM contracts WHERE customer=? ORDER BY version", (customer,))]


def invoice(con, number: str) -> dict:
    r = con.execute("SELECT * FROM invoices WHERE number=?", (number,)).fetchone()
    return dict(r)


def overdue_invoices(con, customer: str, today: str) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT * FROM invoices WHERE customer=? AND status!='bezahlt' AND due<? ORDER BY due", (customer, today))]


def de_money(cents: int) -> list[str]:
    """The ways a German text may write an amount: with and without thousands dots, with one or two decimals."""
    eur, ct = divmod(abs(cents), 100)
    dots = f"{eur:,}".replace(",", ".")
    forms = {f"{dots},{ct:02d}", f"{eur},{ct:02d}"}
    if ct % 10 == 0:
        forms |= {f"{dots},{ct // 10}", f"{eur},{ct // 10}"}
    if ct == 0:
        forms |= {dots, str(eur)}
    return sorted(forms)


def de_hours(h: float) -> list[str]:
    s = f"{h:.2f}".replace(".", ",")
    forms = {s}
    if s.endswith("0"):
        forms.add(s[:-1])
    if s.endswith(",00"):
        forms.add(s[:-3])
    if s.endswith(",50"):
        forms.add(s[:-3] + ",5")
    return sorted(forms)
