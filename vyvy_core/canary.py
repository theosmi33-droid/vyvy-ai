"""Canary test and controlled fallback.

When a model package is loaded, fixed deterministic cases run through the routing path (greedy decoding, constrained output). Every case must pass: these are the abilities that
quantisation damage hits first (tool choice, arguments, abstention). On a failed canary the engine may fall back ONLY to a package that is already approved for release AND fits the
hardware budget; if there is none it refuses with the reason. It never degrades quality quietly and never exceeds the memory limit.

The canary cases are disjoint from the development and the sealed acceptance phrasings (checked by a test).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .hardware import Host, Package, Profile, decide
from .llm import Chat
from .router import ARG_FIELDS, ROUTE_PROMPT, ROUTE_SCHEMA

CANARY_CATALOG = {"mails": {"m1": "E-Mail von Peter Weber: Anfrage Angebot K-200"}, "docs": {"vertrag": "Dienstleistungsvertrag, PDF"}, "sheets": {"rechnungen": "Rechnungsliste, Spalten Nr und Betrag"},
                  "projects": {"p1": "Projekt Neubau Weber"}}
CANARY = [
    ("Welche Termine liegen übermorgen an?", "calendar_day", {"date": "übermorgen"}),
    ("Zeig mir die Aufgaben, deren Frist vorbei ist.", "tasks_overdue", {}),
    ("Wie viele Arbeitsstunden stehen diesen Monat im System?", "time_sum", {"period": "monat"}),
    ("Fasse die Mail von Herrn Weber kurz zusammen.", "mail_summary", {"mail_id": "m1"}),
    ("Verfasse eine Antwort an Peter Weber.", "mail_draft", {"mail_id": "m1"}),
    ("Steht im Vertrag etwas zur Zahlungsfrist?", "pdf_find", {"doc_id": "vertrag"}),
    ("Rechne die Spalte Betrag der Rechnungsliste zusammen.", "sheet_sum", {"sheet_id": "rechnungen", "column": "Betrag"}),
    ("Welche Angaben sind beim Projekt Neubau Weber noch leer?", "project_gaps", {"project_id": "p1"}),
    ("Erinnere mich Donnerstag daran, das Protokoll zu senden.", "task_from_note", {}),
    ("Wie hoch war der Umsatz von Kunde Lehmann 2017?", "none", {}),
]


@dataclass
class CanaryResult:
    passed: bool
    failures: list[dict]


def run_canary(chat: Chat, catalog: dict = CANARY_CATALOG) -> CanaryResult:
    listing = "\n".join(f"{k}: " + "; ".join(f"{i} ({t})" for i, t in v.items()) for k, v in catalog.items())
    fails = []
    for utt, tool, args in CANARY:
        out = chat.complete([{"role": "system", "content": ROUTE_PROMPT + "\nVerfügbar für diese Person:\n" + listing}, {"role": "user", "content": utt}], schema=ROUTE_SCHEMA, max_tokens=160)
        try:
            got = json.loads(out.text)
        except json.JSONDecodeError:
            fails.append({"utterance": utt, "why": "unreadable output"})
            continue
        wrong = [k for k, v in args.items() if str(got.get(k) or "").lower() != str(v).lower()]
        if got.get("tool") != tool or wrong:
            fails.append({"utterance": utt, "expected": tool, "got": got.get("tool"), "wrong_args": wrong})
        extra = [k for k in got if k not in ARG_FIELDS and k != "tool"]
        if extra:
            fails.append({"utterance": utt, "why": f"unexpected fields {extra}"})
    return CanaryResult(not fails, fails)


@dataclass(frozen=True)
class ReleasedPackage:
    package: Package
    quant: str
    released: bool  # approved for release by the owner after the full acceptance of exactly this package


def fallback_after_failure(host: Host, profiles: dict[str, Profile], profile_key: str, failed: str, candidates: list[ReleasedPackage]) -> dict:
    """The first released package, in the order given (best first), that is not the failed one and fits the host and the budget. Otherwise a controlled refusal."""
    for c in candidates:
        if c.package.name == failed or not c.released:
            continue
        d = decide(host, profiles, profile_key, c.package)
        if d["accepted"]:
            return {"action": "fallback", "package": c.package.name, "quant": c.quant, "visible_to_user": True, "memory": d["report"]}
    return {"action": "refuse", "reason": f"canary failed for {failed} and no released package fits the budget of {profile_key} on this host", "visible_to_user": True}
