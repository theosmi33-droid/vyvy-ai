"""Output schema of the routing request with ONE object shape per tool (candidate for the next engine version; not part of the frozen acceptance configuration).

Measured (perf-tasks, Edge Q4_K_M mixed, 4 threads): with the shared schema the model often fills every optional field with null: `{"tool": "tasks_overdue", "date": null, "period": null, ...}` = 75
generated tokens = 7.7 s at 9.6 tokens/s, where `{"tool": "tasks_overdue"}` is 14 tokens = 1.5 s. Generation is bandwidth bound, so every token not generated is time saved, with no change of weights,
quantisation or quality gate. With one shape per tool a field that does not belong to the tool cannot be written at all, and a field is a string or absent, never null.

The arguments stay optional: an unknown value is left out and the engine asks the person (it never makes the model guess an identifier). The list of arguments per tool is derived from the tools,
so a new tool without an entry here fails the test that compares both.
"""

from __future__ import annotations

import json
import re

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


TOOL_NEEDS = {"mail_summary": "mails", "mail_draft": "mails", "pdf_find": "docs", "doc_compare": "docs", "sheet_sum": "sheets", "project_gaps": "projects"}
REQUIRED_ARGS = {"calendar_find": ("query",), "tasks_find": ("query",), "pdf_find": ("query",)}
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


COMPACT_ARGS = {**ARGS_BY_TOOL, "task_from_note": []}  # the engine hands the extraction the person's own words: the model need not copy the note into the route


def compact_grammar(catalog: dict | None) -> str:
    """GBNF for the COMPACT route: one line `tool|argument|argument` instead of a JSON object (`{"tool": "calendar_day", "date": "morgen"}` is 28 generated tokens, `calendar_day|morgen` about 6). Arguments are
    optional and in the order of ARGS_BY_TOOL; an identifier can only be one of the person's catalog (kinds without objects take free text, as in the JSON schema); a value cannot contain the separator or a line
    break. Constrained decoding: nothing outside this grammar can be generated, so the parser below never sees an unknown tool."""
    rules = [r'val ::= [^|\n\r]+']
    names = []
    for tool, args in COMPACT_ARGS.items():
        needs = TOOL_NEEDS.get(tool)
        if catalog is not None and needs and not catalog.get(needs):
            continue  # a tool for objects of a kind the person has none of cannot be chosen: measured, the model wrote a free-text identifier ("mail_id:none") for a mail tool when there was no mail
        slots = []
        for a in args:
            kind = ID_KINDS.get(a)
            ids = sorted((catalog or {}).get(kind) or {}) if kind else []
            slots.append(" | ".join(json_str(i) for i in ids) if ids else "val")
        last = max((i for i, a in enumerate(args) if a in REQUIRED_ARGS.get(tool, ())), default=-1)  # a search word is not optional: "pdf_find|vertrag" without it was measured (the identifier was named, the word was left out)
        head = "".join(f' "|" ({slots[i]})' + ("" if args[i] in REQUIRED_ARGS.get(tool, ()) else "?") for i in range(last + 1))
        tail = ""
        for slot in reversed(slots[last + 1:]):
            tail = f' ("|" ({slot})?{tail})?'
        rules.append(f"t-{tool.replace('_', '-')} ::= " + json_str(tool) + head + tail)
        names.append(f"t-{tool.replace('_', '-')}")
    return "root ::= " + " | ".join(names) + "\n" + "\n".join(rules) + "\n"


def json_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def parse_compact(text: str, catalog: dict | None = None) -> dict | None:
    """The route dict of a compact line, or None when the line names no tool (then the caller treats it as `none`)."""
    parts = (text or "").strip().split("|")
    tool = parts[0].strip().lower()
    if tool not in COMPACT_ARGS:
        return None
    route: dict = {"tool": tool}
    for name, value in zip(COMPACT_ARGS[tool], parts[1:]):
        value = value.strip()
        if not value:
            continue
        kind = ID_KINDS.get(name)
        if kind and (catalog or {}).get(kind) and value not in catalog[kind]:
            continue  # an identifier that is not in the catalog is left out: the engine resolves or asks
        route[name] = value
    return route


def _fold(text: str) -> str:
    return text.casefold().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")


def _grounded(word: str, words: list[str]) -> bool:
    import difflib

    return any(word in w or w in word or difflib.SequenceMatcher(None, word, w).ratio() >= 0.8 for w in words if len(w) >= 3)


def repair_compact(route: dict, utterance: str, catalog: dict | None) -> dict:
    """Two repairs of a compact route that the code can decide without the model (measured on the real model: it copies a sentence of the instructions into a search word, and leaves out the identifier when the request says
    only "the sender"). (1) A search word whose words do not occur in the person's own request is dropped. (2) A mail, document or sheet tool without an identifier gets the only one of the person's catalog."""
    out = dict(route)
    words = re.findall(r"[\wäöüß]+", _fold(utterance or ""))
    q = out.get("query")
    if q and any(len(w) >= 3 and not _grounded(_fold(w), words) for w in re.findall(r"[\wäöüß]+", q)):  # "Kündigungsfrist" for "kuendigungsfrist" is the same word (measured: A06-002)
        del out["query"]
    wanted = {"mail_summary": "mail_id", "mail_draft": "mail_id", "pdf_find": "doc_id", "sheet_sum": "sheet_id", "project_gaps": "project_id"}.get(out.get("tool", ""))
    if wanted and not out.get(wanted):
        ids = list((catalog or {}).get(ID_KINDS[wanted]) or {})
        if len(ids) == 1:
            out[wanted] = ids[0]
    return out


_GBNF_TOKEN = re.compile(r'\s*("(?:[^"\\]|\\.)*"|\[(?:[^\]\\]|\\.)*\]|[A-Za-z][A-Za-z0-9_-]*|[()|?*+])')


def gbnf_to_regex(grammar: str) -> str:
    """The regular expression of a GBNF grammar without recursion (the compact route grammar is one): for runtimes that constrain decoding by a regex (LiteRT-LM with LLGuidance) and have no GBNF. Literals are
    escaped, character classes kept, rule references expanded, groups made non-capturing. A recursive rule raises ValueError."""
    rules: dict[str, str] = {}
    for line in grammar.splitlines():
        if "::=" in line:
            name, body = line.split("::=", 1)
            rules[name.strip()] = body.strip()

    def expand(name: str, stack: tuple[str, ...]) -> str:
        if name in stack:
            raise ValueError(f"rekursive Regel {name}")
        out, pos, body = [], 0, rules[name]
        while pos < len(body):
            m = _GBNF_TOKEN.match(body, pos)
            if not m:
                raise ValueError(f"nicht lesbar in {name}: {body[pos:pos + 20]!r}")
            tok, pos = m.group(1), m.end()
            if tok.startswith('"'):
                out.append("(?:" + re.escape(json.loads(tok)) + ")")
            elif tok.startswith("["):
                out.append(tok)
            elif tok == "(":
                out.append("(?:")
            elif tok in ")|?*+":
                out.append(tok)
            else:
                out.append("(?:" + expand(tok, (*stack, name)) + ")")
        return "".join(out)

    return expand("root", ())


_REGEX_CACHE: dict[str, "re.Pattern"] = {}


def conforms_to_grammar(text: str, grammar: str) -> bool:
    """Does this line belong to the language of the (recursion free) grammar? Used for an OPTIMISTIC free decode: with greedy sampling, a free line that lies in the language is exactly the line that constrained
    decoding would have produced (every token of it was the most probable token overall, so it was also the most probable allowed token). A line outside the language is not used: the caller repeats the call
    with the constraint. The check is a regular expression match, microseconds, and it is the same language that the constraint enforces."""
    rx = _REGEX_CACHE.get(grammar)
    if rx is None:
        rx = _REGEX_CACHE[grammar] = re.compile(gbnf_to_regex(grammar))
    return bool(rx.fullmatch((text or "").strip()))
