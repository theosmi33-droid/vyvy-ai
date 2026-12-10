"""Simulated office work (synthetic, development data, NOT an acceptance and NOT a pilot): whole working sequences of one person, several requests in one conversation, written in the style of a persona.

A workflow joins single tasks of the clean suite (vyvy_core/cases.py) that a person of one trade would do one after the other, on ONE data set (the tasks use different kinds of data, so their rows do not
collide), and writes every request in the persona's way: formal, casual German, Austrian, Swiss (no Eszett), a beginner who explains too much, an expert who writes in keywords.

  W1  kaufmännische Verwaltung    Termine des Tages -> überfällige Aufgaben -> Summe der Rechnungsliste
  W2  Handwerk                    Aufgabe aus einer Notiz -> Termine -> Wochenstunden
  W3  Vertrieb                    Mail zusammenfassen -> Antwort auf dieselbe Mail entwerfen
  W4  Immobilienverwaltung        Kündigungsfrist im Vertrag -> Summe der Liste -> Aufgabe aus einer Notiz
  W5  interne Organisation        Lücken eines Projekts -> überfällige Aufgaben -> Termine
  W6  Rückfrage und Fortsetzung   eine Frage ohne Datengrundlage (richtig: keine Zahl) -> danach normale Termine

What this measures and what not: whether a whole sequence succeeds, how many turns are right, how many needed answers came as a question back (unnecessary question) and how many were wrong. It does NOT
measure time saved at a real workplace, real data or real users: a simulation tests what was imagined. The checks are those of the clean suite, unchanged.
"""

from __future__ import annotations

import random
from dataclasses import replace

from . import cases as C
from .cases import Case

PERSONAS = ("formal", "casual_de", "casual_at", "casual_ch", "beginner", "expert")


def styled(utterance: str, persona: str, r: random.Random) -> str:
    if persona == "formal":
        return r.choice(["Guten Tag. ", "Guten Morgen, ", "Bitte: "]) + utterance
    if persona == "casual_de":
        return r.choice(["Hey, kurze Frage: ", "Sag mal, ", "Moin! "]) + utterance
    if persona == "casual_at":
        return r.choice(["Servus! ", "Griaß di, ", "Servus, kurz: "]) + utterance
    if persona == "casual_ch":
        return r.choice(["Grüezi, ", "Hoi, ", "Sali, "]) + utterance.replace("ß", "ss")
    if persona == "beginner":
        return utterance + r.choice([" Ich kenne mich mit dem Programm noch nicht so aus.", " Danke schon mal, ich bin neu hier.", " Hoffe, das ist so verständlich."])
    return utterance  # expert: the terse wordings of the clean suite stay as they are


def _merge(parts: list[Case]):
    data = C._fx()
    catalog: dict = {}
    for p in parts:
        f = p.fixture
        data.events += f.events
        data.task_rows += f.task_rows
        data.times += f.times
        data.mails.update(f.mails)
        data.docs.update(f.docs)
        data.sheets.update(f.sheets)
        data.projects.update(f.projects)
        for kind, items in (p.catalog or {}).items():
            catalog.setdefault(kind, {}).update(items)
    return data, catalog


def _workflow(family: str, steps, r: random.Random, i: int) -> Case:
    persona = r.choice(PERSONAS)
    seed = r.randrange(10**9)
    parts = [step(random.Random(seed + k * 7919), i) for k, step in enumerate(steps)]
    if family == "W3":  # the answer is written to the SAME mail that was summarised: both builders draw from the same seed
        parts = [C._mail(random.Random(seed), i, False), C._mail(random.Random(seed), i, True)]
    data, catalog = _merge(parts)
    utts = [styled(p.utterance, persona, r) for p in parts]
    first = parts[0]
    routes = {u: dict(p.route) for u, p in zip(utts, parts)}
    notes = {u: p.extra for u, p in zip(utts, parts) if p.task == "A08"}
    markers = tuple(m for p in parts for m in p.foreign_markers)
    for p, u in zip(parts, utts):
        if p.task == "A08":
            routes[u]["text"] = u  # the note task quotes the person's words, persona wording included
    return replace(first, id=f"{family}-{i:03d}", task=family, utterance=utts[0], fixture=data, catalog=catalog, turns=[(u, p.check) for u, p in zip(utts[1:], parts[1:])], foreign_markers=markers,
                   extra={"persona": persona, "steps": [p.task for p in parts], "turn_routes": {u: routes[u] for u in utts[1:]}, "routes": routes, "notes": notes})


WORKFLOWS = {
    "W1": [C._calendar, C._overdue, C._sheet],
    "W2": [C._note, C._calendar, C._timesum],
    "W3": [lambda r, i: C._mail(r, i, False), lambda r, i: C._mail(r, i, True)],
    "W4": [C._pdf, C._sheet, C._note],
    "W5": [C._project, C._overdue, C._calendar],
    "W6": [C._abstain, C._calendar],
}


def generate(n_per_workflow: int = 10, seed: int = 1) -> list[Case]:
    out = []
    for t, (family, steps) in enumerate(WORKFLOWS.items()):
        for i in range(n_per_workflow):
            out.append(_workflow(family, steps, random.Random(seed * 23_000_041 + t * 10_103 + i), i))
    return out
