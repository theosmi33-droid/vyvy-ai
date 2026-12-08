"""Vertragsprüfung (tools/partner_contract_check.py): erkennt sie Abweichungen? Eigene, erfundene Mini-Beschreibung im Aufbau der erzeugten Datei; die echte Datei nur über VYVY_PARTNER_SCHEMA."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import partner_contract_check as pc  # noqa: E402


def schema(task_item="id: string; title: string; due_date: string | null; status: string; assigned_user: string | null;", task_query="scope?: string; status?: string; limit?: number; offset?: number;", with_projects=True):
    def path(p, op, ps=""):
        return f'    "{p}": {{\n        parameters: {{ query?: never; }};\n        /** doc */\n        get: operations["{op}"];\n        put?: never;\n    }};\n'

    paths = path("/api/v1/tasks", "tasks_get") + path("/api/v1/zeit/entries", "zeit_get") + (path("/api/v1/projects/{project_id}", "proj_get") if with_projects else "") + path("/api/v1/assistant/knowledge", "know_get")

    def op(name, query, schema_name):
        return (f'    {name}: {{\n        parameters: {{\n            query?: {{\n' + "".join(f"                {q}\n" for q in query.split(";") if q.strip() and not q.isspace() and q.strip() != "") +
                f'            }};\n        }};\n        responses: {{\n            200: {{\n                content: {{\n                    "application/json": components["schemas"]["{schema_name}"];\n                }};\n            }};\n        }};\n    }};\n')

    ops = (op("tasks_get", task_query.replace(";", ";\n"), "TaskPage") + op("zeit_get", "start?: string;\n end?: string;\n limit?: number;\n offset?: number;", "ZeitPage") + op("proj_get", "", "ProjektAkte") +
           op("know_get", "q: string;\n kinds?: string;\n limit?: number;", "Knowledge"))
    comps = ('        TaskPage: {\n            items: components["schemas"]["TaskItem"][];\n            has_more: boolean;\n        };\n'
             f'        TaskItem: {{\n            {task_item}\n        }};\n'
             '        ZeitPage: {\n            entries: components["schemas"]["ZeitItem"][];\n        };\n        ZeitItem: {\n            id: string;\n            start_at: string;\n            duration_seconds: number;\n        };\n'
             '        ProjektAkte: {\n            name: string;\n        };\n'
             '        Knowledge: {\n            hits: components["schemas"]["Hit"][];\n            unavailable_sources: string[];\n        };\n'
             '        Hit: {\n            kind: string;\n            id: string;\n            title: string;\n            excerpt: string;\n            location: string;\n            date: string;\n            module: string;\n        };\n')
    return f"export interface paths {{\n{paths}}}\nexport interface components {{\n    schemas: {{\n{comps}    }};\n}}\nexport interface operations {{\n{ops}}}\n"


def _fmt(s):
    return s.replace("; ", ";\n            ")


def test_a_matching_description_has_no_deviation():
    assert [r["problems"] for r in pc.check(schema(task_item=_fmt("id: string; title: string; due_date: string | null; status: string; assigned_user: string | null;")))] == [[], [], [], []]


def test_a_missing_item_field_a_missing_query_name_and_a_missing_path_are_found():
    rows = pc.check(schema(task_item=_fmt("id: string; title: string; status: string;")))
    assert any("due_date" in p for p in rows[0]["problems"])
    rows = pc.check(schema(task_query="scope?: string; limit?: number;"))
    assert any("status" in p or "offset" in p for p in rows[0]["problems"])
    rows = pc.check(schema(with_projects=False))
    assert rows[2]["problems"] == ["Pfad oder Methode nicht im Vertrag"]


@pytest.mark.skipif(not os.environ.get("VYVY_PARTNER_SCHEMA"), reason="die echte Beschreibung liegt außerhalb dieses Repositorys")
def test_the_real_description_matches_the_adapters():
    rows = pc.check(Path(os.environ["VYVY_PARTNER_SCHEMA"]).read_text(encoding="utf-8"))
    assert [r["problems"] for r in rows] == [[]] * len(rows)
