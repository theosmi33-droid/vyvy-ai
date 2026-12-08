"""Output schema of the routing request with ONE object shape per tool (candidate for the next engine version; not part of the frozen acceptance configuration).

Measured (perf-tasks, Edge Q4_K_M mixed, 4 threads): with the shared schema the model often fills every optional field with null: `{"tool": "tasks_overdue", "date": null, "period": null, ...}` = 75
generated tokens = 7.7 s at 9.6 tokens/s, where `{"tool": "tasks_overdue"}` is 14 tokens = 1.5 s. Generation is bandwidth bound, so every token not generated is time saved, with no change of weights,
quantisation or quality gate. With one shape per tool a field that does not belong to the tool cannot be written at all, and a field is a string or absent, never null.

The arguments stay optional: an unknown value is left out and the engine asks the person (it never makes the model guess an identifier). The list of arguments per tool is derived from the tools,
so a new tool without an entry here fails the test that compares both.
"""

from __future__ import annotations

from . import tools as T

ARGS_BY_TOOL = {
    "calendar_find": ["query"], "tasks_find": ["query"], "calendar_day": ["date"], "tasks_overdue": [], "time_sum": ["period"], "mail_summary": ["mail_id"], "mail_draft": ["mail_id"], "pdf_find": ["doc_id", "query"], "doc_compare": ["doc_id", "doc_id2"],
    "sheet_sum": ["sheet_id", "column"], "project_gaps": ["project_id"], "task_from_note": ["text"], "none": [], "decline": ["reason"],
}


def per_tool_schema(parts: bool = False) -> dict:
    branches = []
    for tool, args in ARGS_BY_TOOL.items():
        props = {"tool": {"type": "string", "enum": [tool]}, **{a: {"type": "string"} for a in [*args, *(["rest"] if parts else [])]}}  # `rest` (only with parts): the words of the request that this route does NOT cover (further concerns), copied verbatim; absent for a single concern
        branches.append({"type": "object", "properties": props, "required": ["tool"], "additionalProperties": False})
    return {"anyOf": branches}


ID_KINDS = {"mail_id": "mails", "doc_id": "docs", "doc_id2": "docs", "sheet_id": "sheets", "project_id": "projects"}


def catalog_schema(catalog: dict, parts: bool = False) -> dict:
    """The same shapes, but an identifier can only be one that is IN the person's catalog (constrained decoding): a mail id for a document, an id made up from the words, or an id of another person cannot be
    written at all. A kind without objects keeps a free string (the model then says none and the engine asks). The field stays optional: the model may leave it out and the engine resolves or asks."""
    schema = per_tool_schema(parts)
    for branch in schema["anyOf"]:
        for arg, kind in ID_KINDS.items():
            ids = sorted((catalog or {}).get(kind) or {})
            if arg in branch["properties"] and ids:
                branch["properties"][arg] = {"type": "string", "enum": ids}
    return schema


def covers_every_tool() -> bool:
    return set(ARGS_BY_TOOL) == {*T.TOOLS, "none", "decline"}
