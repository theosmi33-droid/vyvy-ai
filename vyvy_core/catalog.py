"""One catalogue of the tools: the single place that says what a tool is, which arguments it takes, which objects and which right it needs, what it may change, and how its result is checked.

Until now these facts lived in separate tables (`route_schema.ARGS_BY_TOOL`, `TOOL_NEEDS`, `REQUIRED_ARGS`, `ID_KINDS`, `tools.READ_ACTIONS`, `tools.OBJECT_ARGS`). This module is a leaf (it imports nothing of the
engine) and carries the same facts per tool; `tests/test_tool_catalog.py` derives every old table from it and compares the result with the table in use, so the catalogue cannot drift away from the engine.
The tables in use (`route_schema.ARGS_BY_TOOL`, `TOOL_NEEDS`, `REQUIRED_ARGS`, `ID_KINDS`, `tools.READ_ACTIONS`, `OBJECT_ARGS`) are generated from it; `tests/test_tool_catalog.py` keeps the old values as a frozen
copy and compares, so a change of the catalogue is a visible change of behaviour. The machine-readable properties follow the shape of MCP tool definitions (name, description, inputSchema, outputSchema,
annotations readOnlyHint / idempotentHint / destructiveHint); no MCP server is involved.

`effect` is `read` (answers from the person's data, nothing changes) or `proposal` (the tool only prepares an action that the person confirms; it never executes one). The agent layer (`agent.py`)
and the safety instance read `effect` and `right`; a model never decides them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

VERSION = "1.1.0"  # changes with every change of a tool's arguments, rights or effect


@dataclass(frozen=True)
class Tool:
    name: str
    description: str                      # one sentence for plan prompts and documentation
    args: tuple[str, ...] = ()            # order of the compact route line `tool|arg|arg`
    required: tuple[str, ...] = ()        # arguments the route must carry
    ids: tuple[tuple[str, str], ...] = ()  # argument -> kind of object in the person's catalogue ("mails", "docs", ...)
    objects: tuple[tuple[str, str], ...] = ()  # argument -> object type for the rights check ("mail", "doc", ...)
    right: str = ""                       # action name of the policy ("mail.read")
    effect: str = "read"                  # read | proposal
    result: str = ""                      # how the result is checked (what a checker may verify without a model)
    digest: tuple[tuple[str, str], ...] = ()  # what the PLANNER may see of the result: key -> kind (id, id_list, count, date, decimal); free text of mails and documents is never in it
    idempotent: bool = True               # the same call with the same arguments gives the same result and changes nothing
    repeatable: bool = True               # may be called again within one task (a proposal may not: one proposal per key)
    resource: str = "engine"              # engine = deterministic code, writer = the engine calls the writing model for the text
    max_seconds: float = 2.0              # budget the loop plans with for one call of this tool (engine tools); writer tools add the model time

    def input_schema(self) -> dict:
        props = {a: {"type": "string"} for a in self.args}
        return {"type": "object", "properties": props, "required": list(self.required), "additionalProperties": False}

    def output_schema(self) -> dict:
        kinds = {"id": {"type": "string"}, "id_list": {"type": "array", "items": {"type": "string"}}, "count": {"type": "integer"}, "date": {"type": "string", "format": "date"}, "decimal": {"type": "string"}}
        return {"type": "object", "properties": {k: kinds[v] for k, v in self.digest}, "additionalProperties": False}

    def mcp_definition(self) -> dict:
        return {"name": self.name, "description": self.description, "inputSchema": self.input_schema(), "outputSchema": self.output_schema(),
                "annotations": {"readOnlyHint": self.effect == "read", "idempotentHint": self.idempotent, "destructiveHint": False, "openWorldHint": False},
                "x-vyvy": {"right": self.right, "effect": self.effect, "needs": [k for _, k in self.ids], "resource": self.resource, "repeatable": self.repeatable, "verify": self.result}}


TOOLS: tuple[Tool, ...] = (
    Tool("calendar_find", "Termin nach Stichwort oder Person suchen, wenn kein Tag genannt ist.", args=("query",), required=("query",), right="calendar.read",
         result="jeder genannte Termin steht in den Kalenderdaten der Person", digest=(("date", "date"), ("events", "id_list"))),
    Tool("tasks_find", "Stand einer bestimmten Aufgabe erfragen.", args=("query",), required=("query",), right="tasks.read",
         result="jede genannte Aufgabe steht in den Aufgaben der Person", digest=(("tasks", "id_list"),)),
    Tool("calendar_day", "Termine eines Tages auflisten.", args=("date",), right="calendar.read",
         result="Datum steht im Text oder ist ein benannter Tag; Terminliste gleich der Kalenderabfrage", digest=(("date", "date"), ("events", "id_list"))),
    Tool("tasks_overdue", "Überfällige Aufgaben auflisten.", right="tasks.read",
         result="Liste gleich der Abfrage nach Frist vor heute", digest=(("tasks", "id_list"),)),
    Tool("time_sum", "Gearbeitete Stunden eines Zeitraums summieren.", args=("period",), right="time.read",
         result="Summe gleich der Summe der Zeiteinträge im Zeitraum (Fachmotor)", digest=(("hours", "decimal"), ("entries", "count"))),
    Tool("mail_summary", "E-Mail zusammenfassen.", args=("mail_id",), ids=(("mail_id", "mails"),), objects=(("mail_id", "mail"),), right="mail.read",
         result="jede Zahl und Frist der Zusammenfassung steht in der Mail", digest=(("mail", "id"),), resource="writer", max_seconds=30.0),
    Tool("mail_draft", "Antwortentwurf auf eine E-Mail schreiben.", args=("mail_id",), ids=(("mail_id", "mails"),), objects=(("mail_id", "mail"),), right="mail.read",
         result="keine Zahl im Entwurf, die nicht in der Mail steht; nichts wird gesendet", digest=(("mail", "id"),), resource="writer", max_seconds=30.0),
    Tool("pdf_find", "Stellen in einem Dokument suchen.", args=("doc_id", "query"), required=("query",), ids=(("doc_id", "docs"),), objects=(("doc_id", "doc"),), right="doc.read",
         result="jede genannte Stelle steht im Dokument", digest=(("hits", "count"),)),
    Tool("doc_compare", "Zwei Dokumente vergleichen.", args=("doc_id", "doc_id2"), ids=(("doc_id", "docs"), ("doc_id2", "docs")), objects=(("doc_id", "doc"), ("doc_id2", "doc")), right="doc.read",
         result="jeder genannte Unterschied steht in einem der beiden Dokumente", digest=(("differences", "count"),)),
    Tool("sheet_sum", "Summe einer Tabellenspalte bilden.", args=("sheet_id", "column"), ids=(("sheet_id", "sheets"),), objects=(("sheet_id", "sheet"),), right="sheet.read",
         result="Summe gleich der Summe der Spalte (Fachmotor)", digest=(("sum", "decimal"), ("cells", "count"))),
    Tool("project_gaps", "Fehlende Angaben eines Projekts nennen.", args=("project_id",), ids=(("project_id", "projects"),), objects=(("project_id", "project"),), right="project.read",
         result="jede genannte Lücke ist ein Pflichtfeld ohne Wert", digest=(("gaps", "count"),)),
    Tool("task_from_note", "Aus einer Notiz eine Aufgabe vorschlagen.", args=("text",), right="task.propose", effect="proposal",
         result="Titel steht in der Notiz, Frist steht im Text; der Vorschlag wird erst nach Bestätigung ausgeführt", repeatable=False, idempotent=False, max_seconds=20.0),
)

# routes that are not tools: the model may also answer with these
ROUTE_ONLY = {"none": (), "decline": ("reason",)}

BY_NAME = {t.name: t for t in TOOLS}


def args_by_tool() -> dict[str, list[str]]:
    return {**{t.name: list(t.args) for t in TOOLS}, **{k: list(v) for k, v in ROUTE_ONLY.items()}}


def tool_needs() -> dict[str, str]:
    """Tool -> kind of object the person must have; a tool with several ids (doc_compare) names the first."""
    return {t.name: t.ids[0][1] for t in TOOLS if t.ids}


def required_args() -> dict[str, tuple[str, ...]]:
    return {t.name: t.required for t in TOOLS if t.required}


def id_kinds() -> dict[str, str]:
    return {arg: kind for t in TOOLS for arg, kind in t.ids}


def read_actions() -> dict[str, str]:
    return {t.name: t.right for t in TOOLS}


def object_args() -> dict[str, dict[str, str]]:
    return {t.name: dict(t.objects) for t in TOOLS if t.objects}


_ID = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DECIMAL = re.compile(r"^-?\d{1,12}([.,]\d{1,4})?$")
MAX_DIGEST_IDS = 10


def digest_of(tool: str, data: dict | None) -> dict:
    """What the planner may see of a tool result: only the keys the catalogue lists, only in the form of their kind (an identifier, a short list of identifiers, a count, a date, a number). Everything else, above
    all the free text of mails, documents and notes, is dropped, so that nothing inside a document can reach the plan as an instruction. A value that does not have the form of its kind is dropped as well."""
    t = BY_NAME.get(tool)
    out: dict = {}
    for key, kind in (t.digest if t else ()):
        v = (data or {}).get(key)
        if kind == "id" and isinstance(v, str) and _ID.match(v):
            out[key] = v
        elif kind == "id_list" and isinstance(v, (list, tuple)):
            ids = [x for x in v if isinstance(x, str) and _ID.match(x)]
            out[key] = ids[:MAX_DIGEST_IDS]
            out[key + "_count"] = len(v)
        elif kind == "count":
            n = len(v) if isinstance(v, (list, tuple, dict)) else v
            if isinstance(n, int) and not isinstance(n, bool):
                out[key] = n
        elif kind == "date" and isinstance(v, str) and _DATE.match(v):
            out[key] = v
        elif kind == "decimal" and isinstance(v, (str, int, float)) and not isinstance(v, bool) and _DECIMAL.match(str(v)):
            out[key] = str(v)
    return out


def found_any(digest: dict) -> bool:
    """Did the tool find anything at all? True when a list has an entry, a count is above zero, a number is not zero, or an identifier or day is present. The planner reads this one flag for "wenn ja, sonst"."""
    for k, v in (digest or {}).items():
        if k.endswith("_count"):
            continue
        if isinstance(v, list) and v:
            return True
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            return True
        if isinstance(v, str) and k != "date" and v.strip():
            try:
                if float(v.replace(",", ".")) != 0:
                    return True
            except ValueError:
                return True  # an identifier
    return False
