"""Robustness probe over the shapes of the independent authors' data (research/acceptance/external): every tool is called on every object of every fixture and must neither raise nor report a tool error.
This looks ONLY at crashes (exception, `tool_error`), never at whether an answer is the expected one: the expected results of the external cases are not used here and not known to the engine."""

import json
from pathlib import Path

import pytest

from vyvy_core import external_cases as ex
from vyvy_core.acceptance import ANNA, GRANTS, TODAY
from vyvy_core.auth import Ledger, Policy
from vyvy_core.llm import Scripted
from vyvy_core.router import ROUTE_SCHEMA, Assistant

FILES = sorted((Path(__file__).resolve().parent.parent / "research" / "acceptance" / "external").glob("*.json"))
ROUTES = lambda c: ([{"tool": "calendar_day", "date": d} for d in ("heute", "morgen", "übermorgen")] + [{"tool": "tasks_overdue"}] + [{"tool": "time_sum", "period": p} for p in ("woche", "monat", "2026-11-01..2026-12-31")]  # noqa: E731
                    + [{"tool": "mail_summary", "mail_id": i} for i in c.fixture.mails] + [{"tool": "mail_draft", "mail_id": i} for i in c.fixture.mails]
                    + [{"tool": "pdf_find", "doc_id": i, "query": "Kündigung Frist Preis"} for i in c.fixture.docs] + [{"tool": "sheet_sum", "sheet_id": i, "column": col} for i, s in c.fixture.sheets.items() for col in (s["rows"][0] if s["rows"] else [])]
                    + [{"tool": "project_gaps", "project_id": i} for i in c.fixture.projects] + [{"tool": "task_from_note", "text": "Angebot bis Freitag für Herrn Weber"}]
                    + [{"tool": "doc_compare", "doc_id": a, "doc_id2": b} for a in c.fixture.docs for b in c.fixture.docs])


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_tool_raises_on_the_data_shapes_of_the_independent_authors(path):
    cases, _ = ex.load([path])
    seen = 0
    for c in cases:
        for route in ROUTES(c):
            chat = Scripted(lambda m, s, r=route: json.dumps(r) if s is ROUTE_SCHEMA else (json.dumps({"title": "Angebot", "due": None, "person": None}) if "Sprachnotiz" in m[0]["content"] else "x"))
            a = Assistant(chat, c.fixture, Policy({k: set(v) for k, v in GRANTS.items()}, c.fixture.owner_of), Ledger(), today=lambda: TODAY)
            ans = a.ask(ANNA, c.utterance, c.catalog)
            assert ans.trace.get("error") != "tool_error", (c.id, route, ans.trace)
            seen += 1
    assert seen > 100
