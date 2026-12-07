"""Semantic check of a tool choice against the request: the right customer, mail, document, table, project, not only a valid schema.

A schema-valid call can still point at the wrong object (a quantised or small model may pick a neighbouring identifier). The check compares the names the request mentions with the
title of the chosen object and with the titles of its alternatives. A mismatch is not repaired: the assistant asks which one is meant, or says that no such object exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ID_ARGS = {"mail_id": "mails", "doc_id": "docs", "sheet_id": "sheets", "project_id": "projects"}
NAME_CUE = re.compile(r"\b(?:Herr|Herrn|Frau|von|an|für|Kunde|Kunden)\s+(?:(?:Herr|Herrn|Frau)\s+)?([A-ZÄÖÜ][\wäöüß-]{2,})")
STOP = {"Herr", "Herrn", "Frau", "uns", "mir", "dir", "ihnen", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"}


@dataclass
class Check:
    ok: bool
    reason: str = ""
    question: str = ""


def _fold(s: str) -> str:
    return s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")


def names_in_request(utterance: str) -> list[str]:
    return [m.group(1) for m in NAME_CUE.finditer(utterance) if m.group(1) not in STOP]


def entity_check(utterance: str, args: dict, catalog: dict) -> Check:
    names = names_in_request(utterance)
    if not names:
        return Check(True)
    for arg, kind in ID_ARGS.items():
        chosen = args.get(arg)
        if not chosen:
            continue
        titles = catalog.get(kind, {})
        chosen_title = _fold(titles.get(chosen, ""))
        for n in names:
            if _fold(n) in chosen_title:
                continue
            others = [i for i, t in titles.items() if i != chosen and _fold(n) in _fold(t)]
            if others:
                return Check(False, f"request names '{n}', chosen {chosen} does not match, {others[0]} does", f"Meinen Sie „{titles[others[0]]}“ statt „{titles.get(chosen, chosen)}“?")
            if titles:
                return Check(False, f"request names '{n}', no object of kind {kind} carries that name", f"Ich finde dazu keinen Eintrag mit dem Namen „{n}“. Welchen meinen Sie?")
    return Check(True)
