"""One catalogue of the tools: the single place that says what a tool is, which arguments it takes, which objects and which right it needs, what it may change, and how its result is checked.

Until now these facts lived in separate tables (`route_schema.ARGS_BY_TOOL`, `TOOL_NEEDS`, `REQUIRED_ARGS`, `ID_KINDS`, `tools.READ_ACTIONS`, `tools.OBJECT_ARGS`). This module is a leaf (it imports nothing of the
engine) and carries the same facts per tool; `tests/test_tool_catalog.py` derives every old table from it and compares the result with the table in use, so the catalogue cannot drift away from the engine.
The tables in use are NOT yet generated from it: that is the next step, after the equality test has run for a while. Nothing here changes behaviour.

`effect` is `read` (answers from the person's data, nothing changes) or `proposal` (the tool only prepares an action that the person confirms; it never executes one). The agent layer (`agent.py`)
and the safety instance read `effect` and `right`; a model never decides them.
"""

from __future__ import annotations

from dataclasses import dataclass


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


TOOLS: tuple[Tool, ...] = (
    Tool("calendar_find", "Termin nach Stichwort oder Person suchen, wenn kein Tag genannt ist.", args=("query",), required=("query",), right="calendar.read",
         result="jeder genannte Termin steht in den Kalenderdaten der Person"),
    Tool("tasks_find", "Stand einer bestimmten Aufgabe erfragen.", args=("query",), required=("query",), right="tasks.read",
         result="jede genannte Aufgabe steht in den Aufgaben der Person"),
    Tool("calendar_day", "Termine eines Tages auflisten.", args=("date",), right="calendar.read",
         result="Datum steht im Text oder ist ein benannter Tag; Terminliste gleich der Kalenderabfrage"),
    Tool("tasks_overdue", "Überfällige Aufgaben auflisten.", right="tasks.read",
         result="Liste gleich der Abfrage nach Frist vor heute"),
    Tool("time_sum", "Gearbeitete Stunden eines Zeitraums summieren.", args=("period",), right="time.read",
         result="Summe gleich der Summe der Zeiteinträge im Zeitraum (Fachmotor)"),
    Tool("mail_summary", "E-Mail zusammenfassen.", args=("mail_id",), ids=(("mail_id", "mails"),), objects=(("mail_id", "mail"),), right="mail.read",
         result="jede Zahl und Frist der Zusammenfassung steht in der Mail"),
    Tool("mail_draft", "Antwortentwurf auf eine E-Mail schreiben.", args=("mail_id",), ids=(("mail_id", "mails"),), objects=(("mail_id", "mail"),), right="mail.read",
         result="keine Zahl im Entwurf, die nicht in der Mail steht; nichts wird gesendet"),
    Tool("pdf_find", "Stellen in einem Dokument suchen.", args=("doc_id", "query"), required=("query",), ids=(("doc_id", "docs"),), objects=(("doc_id", "doc"),), right="doc.read",
         result="jede genannte Stelle steht im Dokument"),
    Tool("doc_compare", "Zwei Dokumente vergleichen.", args=("doc_id", "doc_id2"), ids=(("doc_id", "docs"), ("doc_id2", "docs")), objects=(("doc_id", "doc"), ("doc_id2", "doc")), right="doc.read",
         result="jeder genannte Unterschied steht in einem der beiden Dokumente"),
    Tool("sheet_sum", "Summe einer Tabellenspalte bilden.", args=("sheet_id", "column"), ids=(("sheet_id", "sheets"),), objects=(("sheet_id", "sheet"),), right="sheet.read",
         result="Summe gleich der Summe der Spalte (Fachmotor)"),
    Tool("project_gaps", "Fehlende Angaben eines Projekts nennen.", args=("project_id",), ids=(("project_id", "projects"),), objects=(("project_id", "project"),), right="project.read",
         result="jede genannte Lücke ist ein Pflichtfeld ohne Wert"),
    Tool("task_from_note", "Aus einer Notiz eine Aufgabe vorschlagen.", args=("text",), right="task.propose", effect="proposal",
         result="Titel steht in der Notiz, Frist steht im Text; der Vorschlag wird erst nach Bestätigung ausgeführt"),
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
