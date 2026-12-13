"""Semantic check of a tool choice against the request: the right customer, mail, document, table, project, not only a valid schema.

A schema-valid call can still point at the wrong object (a quantised or small model may pick a neighbouring identifier). The check compares the names the request mentions with the
title of the chosen object and with the titles of its alternatives. A mismatch is not repaired: the assistant asks which one is meant, or says that no such object exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ID_ARGS = {"mail_id": "mails", "doc_id": "docs", "doc_id2": "docs", "sheet_id": "sheets", "project_id": "projects"}
NAME_CUE = re.compile(r"\b(?:Herr|Herrn|Frau|von|an|für|Kunde|Kunden)\s+(?:(?:Herr|Herrn|Frau)\s+)?([A-ZÄÖÜ][\wäöüß-]{2,})")
STOP = {"Herr", "Herrn", "Frau", "uns", "mir", "dir", "ihnen", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"}


@dataclass
class Check:
    ok: bool
    reason: str = ""
    question: str = ""


def _fold(s: str) -> str:
    return s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")


BOILERPLATE = {"mail", "email", "von", "pdf", "dokument", "datei", "spalten", "spalte", "projekt", "und", "die", "der", "das", "den", "dem", "ein", "eine", "mir", "mal", "was", "will", "bitte"}


def _tokens(text: str) -> set[str]:
    return (set(re.findall(r"[a-z]{3,}", _fold(text))) | set(re.findall(r"(?<![a-z0-9])\d{1,6}(?![a-z0-9])", _fold(text)))) - BOILERPLATE  # a number is a token even when short ("Halle 3" against "Halle 1")


def _overlap(u: set[str], t: set[str]) -> int:
    """How many words of the request stand in the title: equal, or a compound that begins with the other ("Reklamationsmail" / "Reklamation")."""
    return sum(1 for w in u if w in t or any(len(w) >= 6 and len(x) >= 6 and (w.startswith(x) or x.startswith(w)) for x in t))


def _tied(utterance: str, titles: dict) -> list[str]:
    """Objects whose titles share the MOST words with the request, when that is more than one and the best overlap is not zero: nothing in the request tells them apart."""
    if len(titles) < 2:
        return []
    u = _tokens(utterance)
    score = {i: _overlap(u, _tokens(t)) for i, t in titles.items()}
    best = max(score.values())
    return [i for i, v in score.items() if v == best] if best > 0 else []


def names_in_request(utterance: str, catalog: dict | None = None) -> list[str]:
    """Names the request mentions. After a form of address (Herr, Frau, Kunde) every capitalised word is a name; after a plain preposition ("für Kündigung", "von Vertrag") only a word that occurs in some
    catalog title is taken as a name, otherwise it is an ordinary noun and not checked (measured: "Frist für Kündigung" was taken as a person)."""
    known = set()
    for titles in (catalog or {}).values():
        for t in titles.values():
            known |= _tokens(t)
    out = []
    for m in NAME_CUE.finditer(utterance):
        word = m.group(1)
        if word in STOP:
            continue
        salutation = bool(re.search(r"\b(?:Herr|Herrn|Frau|Kunde|Kunden)\b", m.group(0)))
        if salutation or catalog is None or _fold(word) in known:
            out.append(word)
    return out


def entity_check(utterance: str, args: dict, catalog: dict, ties_allowed: tuple[str, ...] = (), seen: dict[str, set[str]] | None = None, same: dict[str, object] | None = None) -> Check:
    names = names_in_request(utterance, catalog)
    for arg, kind in ID_ARGS.items():
        chosen = args.get(arg)
        if not chosen:
            continue
        titles = catalog.get(kind, {})
        chosen_title = _fold(titles.get(chosen, ""))
        if arg in ("doc_id", "doc_id2") and args.get("doc_id") and args.get("doc_id2"):  # a comparison names both documents: a name may belong to either
            chosen_title = _fold(titles.get(args["doc_id"], "") + " " + titles.get(args["doc_id2"], ""))
        for n in names:
            if _fold(n) in chosen_title:
                continue
            others = [i for i, t in titles.items() if i != chosen and _fold(n) in _fold(t)]
            if others:
                return Check(False, f"request names '{n}', chosen {chosen} does not match, {others[0]} does", f"Meinen Sie „{titles[others[0]]}“ statt „{titles.get(chosen, chosen)}“?")
            if titles:
                return Check(False, f"request names '{n}', no object of kind {kind} carries that name", f"Ich finde dazu keinen Eintrag mit dem Namen „{n}“. Welchen meinen Sie?")
        pool = {i: tt for i, tt in titles.items() if i not in (seen or {}).get(arg, set())} if seen and re.search(r"(?i)\bander\w*\b", utterance) and chosen not in (seen or {}).get(arg, set()) else titles  # "the other one" cannot be one that was already talked about
        tied = [] if arg in ties_allowed else _tied(utterance, pool)
        if len(tied) > 1 and same and len({same.get(i, i) for i in tied}) == 1:  # the tied objects have the same content (a document and its copy): there is nothing to ask
            continue
        if len(tied) > 1:  # several objects fit the request equally well (two senders called Weber): the person is asked, nothing is picked silently
            opts = " oder ".join(f"„{titles[i]}“" for i in tied[:3])
            return Check(False, f"request fits {len(tied)} objects of kind {kind} equally", f"Meinen Sie {opts}?")
    return Check(True)


IDENTIFIER = re.compile(r"(?<![\w-])([A-Za-z]{1,6}-\d{2,4}(?:-\d{1,6})+|[A-Za-z]{1,5}\d{4,})(?![\w-])")


def identifier_object(utterance: str, titles: dict) -> str | None:
    """An identifier the request spells out ("RE-2026-0024", an invoice or order number) that stands in the title of exactly ONE object: that object is meant, whatever neighbour the model picked. Exact
    match only (case ignored); no identifier, no match or several matches give None and the other checks decide."""
    found = {m.group(1).lower() for m in IDENTIFIER.finditer(utterance)}
    if not found:
        return None
    hit = {i for i, t in titles.items() if any(re.search(r"(?<![\w-])" + re.escape(x) + r"(?![\w-])", t.lower()) for x in found)}
    return next(iter(hit)) if len(hit) == 1 else None
