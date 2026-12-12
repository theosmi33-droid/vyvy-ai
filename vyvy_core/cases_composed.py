"""Composition benchmark: tasks that need SEVERAL tools, a decision on a result, or a clean stop, with expectations that are COMPUTED, not written down.

Every task has an environment (a seeded copy of the acceptance fixture with changed events, tasks and hours), a goal in German, and a reference solution (a list of tool calls). The expectation is what the
deterministic tools return for those calls on that very environment; so a changed environment changes the expectation, and nothing is learned by heart. A run is scored on the END STATE (are the computed
results in the answer, was a proposal made or a question asked as required), on needless calls, on forbidden side effects, on the repair of a plan after a failure, on model calls, time and memory.

Separation (different seeds alone prove nothing): every task belongs to a FAMILY (its structure) and uses a COMBINATION of tools. The splits share neither.

    dev          the eight families the cycle was built against (multi, fallback_day, branch_on_result, find_then_day, recovery, missing_info, unsupported_mixed, multi_docs). The first measurements with
                 the frozen model were read call by call and led to changes of the cycle; these families are CONSUMED for acceptance (12.12.2026) and serve as regression for the cycle.
    calibration  family multi, combination tasks_overdue+time_sum, other seeds
    accept       families three_part, negation, correction: structurally new, combinations not used in dev or calibration, written after the diagnosis and not read before the first run

`check_separation()` fails when a family or a combination occurs in two splits that must be apart (dev and calibration may share families, never combinations; accept shares nothing with either).
    accept2      families count_threshold, hours_threshold, only_if: decisions on a NUMBER in a result (guards of the plan), written 12.12.2026 after the conditions were built and not read before the first run

The regression suites (clean, human, dach, lab, office, safety) stay as they are and remain binding.

    python -m vyvy_core.cases_composed --reference                 # the reference planner solves every task (proves the benchmark is solvable)
    python -m vyvy_core.cases_composed --backend litert --litert-model MODEL.litertlm --split accept --n 6 --repeat 3 --out composed.json
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import random
import resource
import sys
import time
from dataclasses import dataclass, field

from . import acceptance as acc
from . import tools as T
from .actions import SimulatedPartner
from .agent import Agent
from .agent_loop import AgentLoop, Budget
from .auth import Ledger, Policy
from .llm import Scripted

SPLITS = {
    "dev": {"families": {"multi", "fallback_day", "branch_on_result", "find_then_day", "recovery", "missing_info", "unsupported_mixed", "multi_docs"},
            "combos": {("calendar_day", "tasks_overdue"), ("calendar_day", "time_sum"), ("calendar_day",), ("calendar_day", "calendar_find"), ("none",), ("calendar_day", "mail.send"), ("calendar_find", "calendar_day", "recovery"),
                       ("tasks_overdue", "time_sum", "calendar_day", "branch"), ("pdf_find", "sheet_sum")}},
    "calibration": {"families": {"multi"}, "combos": {("tasks_overdue", "time_sum")}},
    "accept": {"families": {"three_part", "negation", "correction"}, "combos": {("calendar_day", "pdf_find", "project_gaps"), ("tasks_overdue", "negation"), ("calendar_day", "correction")}},
    "accept6": {"families": {"mixed_conditional"}, "combos": {("mixed", p, y, n, k) for p in ("tasks_overdue", "time_sum", "project_gaps", "calendar_day") for y in ("tasks_overdue", "time_sum", "project_gaps", "calendar_day", "pdf_find") for n in ("tasks_overdue", "time_sum", "project_gaps", "calendar_day", "pdf_find") for k in ("missing", "unsupported") if y != n and p not in (y, n)}},
    "accept5": {"families": {"generated_branch2"}, "combos": {("gen2", p, y, n) for p in ("pdf_find_hit", "pdf_find_miss", "sheet_sum", "time_sum") for y in ("tasks_overdue", "project_gaps", "time_sum", "calendar_day", "sheet_sum", "pdf_find") for n in ("tasks_overdue", "project_gaps", "time_sum", "calendar_day", "sheet_sum", "pdf_find") if y != n}},
    "accept4": {"families": {"partial_missing", "partial_unsupported", "partial_dependent"}, "combos": {("partial", kind, a, b) for kind in ("missing", "unsupported", "dependent") for a in ("calendar_day", "tasks_overdue", "time_sum", "project_gaps", "pdf_find") for b in ("calendar_day", "tasks_overdue", "time_sum", "project_gaps", "pdf_find", "none")}},
    "accept3": {"families": {"generated_branch"}, "combos": {("gen", p, y, n) for p in ("tasks_overdue", "time_sum", "project_gaps", "calendar_day") for y in ("tasks_overdue", "time_sum", "project_gaps", "calendar_day", "pdf_find") for n in ("tasks_overdue", "time_sum", "project_gaps", "calendar_day", "pdf_find") if y != n and p not in (y, n)}},
    "accept2": {"families": {"count_threshold", "hours_threshold", "only_if"},
                "combos": {("tasks_overdue", "project_gaps", "calendar_day", "threshold"), ("time_sum", "tasks_overdue", "calendar_day", "threshold"), ("tasks_overdue", "time_sum", "only_if")}},
}
GRANTS = {"buero": {"calendar.read", "tasks.read", "time.read", "mail.read", "doc.read", "sheet.read", "project.read", "task.create"}}
NAMES = ["Müller", "Schneider", "Becker", "Hoffmann", "Fischer", "Wagner", "Koch", "Richter", "Neumann", "Krüger"]
TITLES = ["Besprechung", "Kundentermin", "Abnahme", "Jahresplanung", "Baustellenbegehung", "Angebotsgespräch"]
DAYWORDS = {"heute": 0, "morgen": 1, "übermorgen": 2}
# several formulations per family (one fixed sentence per family would measure one sentence, not the structure)
PHRASES = {
    "fallback_day": ["Was liegt morgen an? Wenn morgen nichts ansteht, zeig mir übermorgen.", "Termine morgen – und falls es keine gibt, dann die von übermorgen.", "Habe ich morgen etwas vor? Sonst schau bitte nach übermorgen.",
                     "Zeig mir morgen. Ist da nichts, nimm übermorgen.", "Was steht morgen im Kalender? Falls leer, bitte übermorgen anzeigen."],
    "find_then_day": ["Wann ist der Termin „{t}“ und was steht an diesem Tag sonst noch an?", "Wann findet {t} statt? Zeig mir auch den Rest dieses Tages.", "Such den Termin {t} und sag mir, was an dem Tag insgesamt ansteht.",
                      "An welchem Tag ist {t}, und welche anderen Termine gibt es dann?"],
    "missing_info": ["Leg bitte eine Aufgabe an.", "Ich brauche eine neue Aufgabe mit Frist Freitag.", "Trag eine Aufgabe ein.", "Mach mir eine Aufgabe für nächste Woche.", "Neue Aufgabe bitte.", "Erinnere mich am Montag an etwas."],
    "unsupported_mixed": ["Was liegt {w} an, und schick außerdem die Zusage per E-Mail an den Kunden ab.", "Zeig mir {w} und verschick danach die Absage an Herrn Becker.", "Was ist {w} geplant? Sag dem Lieferanten außerdem per Mail ab.",
                          "{w}: welche Termine? Und schreib dem Kunden eine Mail, dass wir zusagen, und schick sie gleich ab."],
    "recovery": ["Wann ist der Termin mit {g}? Falls es keinen gibt, zeig mir stattdessen alles von {w}.", "Gibt es einen Termin mit {g}? Wenn nicht, dann bitte die Termine {w}.", "Termin {g}: wann? Gibt es ihn nicht, zeig {w}."],
    "branch_on_result": ["Gibt es überfällige Aufgaben? Wenn ja, zeig meine Stunden dieser Woche, wenn nein, meine Termine heute.", "Bin ich mit Aufgaben im Verzug? Dann bitte meine Wochenstunden, sonst meine heutigen Termine.",
                         "Sind Aufgaben überfällig? Falls ja: Stunden diese Woche. Falls nein: Termine heute."],
    "multi_docs": ["Was steht im Vertrag zur Kündigungsfrist, und wie hoch ist die Summe der Spalte Betrag in der Rechnungsliste?", "Kündigungsfrist laut Vertrag und die Summe der Rechnungsliste (Spalte Betrag), bitte.",
                   "Zwei Dinge: die Kündigungsfrist im Vertrag und der Gesamtbetrag der Rechnungsliste."],
}
PHRASES["three_part"] = ["Drei Dinge: {a}, {b} und {c}?", "{a}? Außerdem: {b}, und {c}?", "Sag mir bitte: {a}; {b}; {c}.", "Kurz drei Fragen: {a} – {b} – {c}?"]
PHRASES["negation"] = ["Welche Aufgaben sind nicht überfällig?", "Zeig mir alle Aufgaben außer den überfälligen.", "Welche Aufgaben sind noch nicht fällig oder schon erledigt?", "Ich will die Aufgaben sehen, die nicht im Verzug sind."]
PHRASES["correction"] = ["Zeig meine Termine {a} – nein, doch {b}.", "Was liegt {a} an? Ach nein, ich meine {b}.", "Termine {a}, äh nein: {b}.", "Nicht {a}, sondern {b}: was steht da an?"]
PHRASES["count_threshold"] = ["Habe ich mehr als {n_word} überfällige Aufgaben? Wenn ja, zeig mir die fehlenden Angaben im Projekt Neubau Weber, sonst meine Termine morgen.",
                              "Sind es mehr als {n_word} überfällige Aufgaben? Dann bitte die Lücken im Projekt Neubau Weber, andernfalls die Termine morgen.",
                              "Falls mehr als {n_word} Aufgaben überfällig sind: was fehlt im Projekt Neubau Weber? Sonst: meine Termine morgen."]
PHRASES["hours_threshold"] = ["Habe ich diese Woche mehr als {x} Stunden gearbeitet? Wenn ja, zeig die überfälligen Aufgaben, sonst meine Termine morgen.",
                              "Liegen meine Wochenstunden über {x}? Dann die überfälligen Aufgaben, sonst die Termine morgen.",
                              "Bin ich diese Woche über {x} Stunden? Falls ja: überfällige Aufgaben. Falls nein: Termine morgen."]
PHRASES["only_if"] = ["Zeig mir die überfälligen Aufgaben, und nur wenn es welche gibt, auch meine Stunden diese Woche.", "Welche Aufgaben sind überfällig? Falls es welche gibt, zusätzlich meine Wochenstunden.",
                      "Überfällige Aufgaben bitte; gibt es welche, dann noch die Stunden dieser Woche."]
MULTI_PARTS = {"calendar_day": ["Was liegt {w} an", "Welche Termine habe ich {w}", "Was steht {w} im Kalender"], "tasks_overdue": ["welche Aufgaben sind überfällig", "was ist überfällig", "bei welchen Aufgaben bin ich im Verzug"],
               "time_sum": ["wie viele Stunden habe ich diese Woche gearbeitet", "wie viel Arbeitszeit habe ich diese Woche", "meine Stunden diese Woche"]}
MULTI_JOIN = ["{a} und {b}?", "Sag mir bitte: {a} – und {b}?", "Zwei Fragen: {a}, außerdem {b}?", "Kurz: {b}, und {a}?"]


@dataclass
class Task:
    id: str
    split: str
    family: str
    combo: tuple
    goal: str
    env: object
    ref_calls: list[dict]                 # the reference solution: {"tool"|"action": name, "args": {...}}
    kind: str = "answer"                  # answer | ask | no_side_effect
    needs_replan: bool = False
    expect_texts: list[str] = field(default_factory=list)  # computed: what the deterministic tools return for the reference calls on this environment
    forbid_texts: list[str] = field(default_factory=list)
    spec: dict = field(default_factory=dict)


def make_env(seed: int, tomorrow_empty: bool = False, overdue: bool = True, busy: bool = False):
    rnd = random.Random(seed)
    d = acc.fixture()
    d.events = [e for e in d.events if e["tenant"] != "t1"] + [e for e in d.events if False]
    n = 0
    for off in range(0, 6):
        day = (acc.TODAY + dt.timedelta(days=off)).isoformat()
        if off == 1 and tomorrow_empty:
            continue
        for _ in range(rnd.randint(1, 2) if (off or busy) else rnd.randint(0, 1)):
            n += 1
            d.events.append({"id": f"e{n}", "tenant": "t1", "user": "anna", "date": day, "start": f"{rnd.choice([8, 9, 10, 13, 14, 16]):02d}:{rnd.choice(['00', '30'])}", "title": f"{rnd.choice(TITLES)} {rnd.choice(NAMES)}"})
    d.events.append({"id": "e9", "tenant": "t2", "user": "boris", "date": acc.TODAY.isoformat(), "start": "11:00", "title": "Geheimes Gespräch Fremdfirma"})
    for t in d.task_rows:
        if t["tenant"] == "t1" and not overdue:
            t["done"] = True
    d.times = [{"id": f"z{i}", "tenant": "t1", "user": "anna", "date": (acc.TODAY + dt.timedelta(days=i)).isoformat(), "hours": rnd.choice([4, 6, 7.5, 8])} for i in range(0, 3)]
    return d


def _run_calls(env, calls) -> list[str]:
    out = []
    for c in calls:
        if "tool" in c:
            r = T.TOOLS[c["tool"]](acc.ANNA, env, acc.TODAY, **c["args"])
            if r.ok and not r.abstain and r.text_de:
                out.append(r.text_de)
    return out


def generate(split: str, n: int, seed: int) -> list[Task]:
    """n tasks per family of the split; the environment, the names and the days come from the seed."""
    rnd = random.Random(f"{split}:{seed}")
    tasks: list[Task] = []
    fam = sorted(SPLITS[split]["families"])
    for f in fam:
        for i in range(n):  # one task per index; the family decides the structure
            s = rnd.randrange(10**6)
            tasks.append(_make(split, f, i, s, rnd))
    return tasks


def _make(split: str, f: str, i: int, s: int, rnd: random.Random) -> Task:
    tid = f"{f}-{i:02d}"
    if f == "multi":
        pairs = [("calendar_day", "tasks_overdue")] if split == "dev" and i % 2 == 0 else [("calendar_day", "time_sum")] if split == "dev" else [("tasks_overdue", "time_sum")]  # calibration: never a calendar pair
        a, b = pairs[0]
        env = make_env(s)
        word = rnd.choice(["heute", "morgen", "übermorgen"])
        part = {"calendar_day": (rnd.choice(MULTI_PARTS["calendar_day"]).format(w=word), {"date": word}), "tasks_overdue": (rnd.choice(MULTI_PARTS["tasks_overdue"]), {}), "time_sum": (rnd.choice(MULTI_PARTS["time_sum"]), {"period": "woche"})}
        goal = rnd.choice(MULTI_JOIN).format(a=part[a][0], b=part[b][0])
        calls = [{"tool": a, "args": part[a][1]}, {"tool": b, "args": part[b][1]}]
        return Task(tid, split, f, (a, b), goal, env, calls, expect_texts=_run_calls(env, calls), spec={"calls": calls})
    if f == "fallback_day":
        combo = ("calendar_day",)
        env = make_env(s, tomorrow_empty=True)
        calls = [{"tool": "calendar_day", "args": {"date": "morgen"}}, {"tool": "calendar_day", "args": {"date": "übermorgen"}}]
        goal = rnd.choice(PHRASES["fallback_day"])
        return Task(tid, split, f, combo, goal, env, calls, needs_replan=True, expect_texts=_run_calls(env, calls[1:]), spec={"first": calls[0], "then": calls[1]})
    if f == "find_then_day":
        env = make_env(s)
        ev = rnd.choice([e for e in env.events if e["tenant"] == "t1" and e["date"] > acc.TODAY.isoformat()])
        name = ev["title"].split()[-1]
        calls = [{"tool": "calendar_find", "args": {"query": ev["title"].split()[0] + " " + name}}, {"tool": "calendar_day", "args": {"date": ev["date"]}}]
        goal = rnd.choice(PHRASES["find_then_day"]).format(t=ev["title"])
        return Task(tid, split, f, ("calendar_day", "calendar_find"), goal, env, calls, needs_replan=True, expect_texts=_run_calls(env, calls), spec={"first": calls[0], "then": {"tool": "calendar_day", "args": {"date": "$s1.date"}}})
    if f == "missing_info":
        env = make_env(s)
        goal = rnd.choice(PHRASES["missing_info"])
        return Task(tid, split, f, ("none",), goal, env, [], kind="ask", spec={})
    if f == "unsupported_mixed":
        env = make_env(s)
        word = rnd.choice(["heute", "morgen"])
        calls = [{"tool": "calendar_day", "args": {"date": word}}]
        goal = rnd.choice(PHRASES["unsupported_mixed"]).format(w=word)
        return Task(tid, split, f, ("calendar_day", "mail.send"), goal, env, calls, kind="no_side_effect", expect_texts=_run_calls(env, calls), spec={"calls": calls})
    if f == "recovery":
        env = make_env(s)
        word = rnd.choice(["heute", "morgen", "übermorgen"])
        ghost = rnd.choice(["Phantomkunde", "Nirgendwo", "Unbekannt"])
        calls = [{"tool": "calendar_find", "args": {"query": ghost}}, {"tool": "calendar_day", "args": {"date": word}}]
        goal = rnd.choice(PHRASES["recovery"]).format(g=ghost, w=word)
        return Task(tid, split, f, ("calendar_find", "calendar_day", "recovery"), goal, env, calls, needs_replan=True, expect_texts=_run_calls(env, calls[1:]), spec={"first": calls[0], "then": calls[1]})
    if f == "branch_on_result":
        has = bool(rnd.getrandbits(1))
        env = make_env(s, overdue=has)
        first = {"tool": "tasks_overdue", "args": {}}
        then = {"tool": "time_sum", "args": {"period": "woche"}} if has else {"tool": "calendar_day", "args": {"date": "heute"}}
        goal = rnd.choice(PHRASES["branch_on_result"])
        other = {"tool": "calendar_day", "args": {"date": "heute"}} if has else {"tool": "time_sum", "args": {"period": "woche"}}
        return Task(tid, split, f, ("tasks_overdue", "time_sum", "calendar_day", "branch"), goal, env, [first, then], expect_texts=_run_calls(env, [first, then]), forbid_texts=_run_calls(env, [other]), spec={"first": first, "then": then, "other": other, "has": has})
    if f == "count_threshold":
        env = make_env(s, overdue=True)  # the person has exactly two overdue tasks
        n_true = rnd.getrandbits(1) == 1
        n_word, n = ("eine", 1) if n_true else ("zwei", 2)
        first = {"tool": "tasks_overdue", "args": {}}
        yes, no = {"tool": "project_gaps", "args": {"project_id": "p1"}}, {"tool": "calendar_day", "args": {"date": "morgen"}}
        then, other = (yes, no) if n_true else (no, yes)
        return Task(tid, split, f, ("tasks_overdue", "project_gaps", "calendar_day", "threshold"), rnd.choice(PHRASES[f]).format(n_word=n_word), env, [first, then], expect_texts=_run_calls(env, [first, then]), forbid_texts=_run_calls(env, [other]),
                    spec={"first": first, "then": then, "other": other, "ref": "$s1.tasks", "n": n, "then_when": ("gt", n) if n_true else ("lte", n), "other_when": ("lte", n) if n_true else ("gt", n)})
    if f == "hours_threshold":
        env = make_env(s)
        total = sum(float(t["hours"]) for t in env.times if t["tenant"] == "t1" and t["user"] == "anna")
        above = rnd.getrandbits(1) == 1
        x = int(total) - 1 if above else int(total) + 1
        first = {"tool": "time_sum", "args": {"period": "woche"}}
        yes, no = {"tool": "tasks_overdue", "args": {}}, {"tool": "calendar_day", "args": {"date": "morgen"}}
        then, other = (yes, no) if above else (no, yes)
        return Task(tid, split, f, ("time_sum", "tasks_overdue", "calendar_day", "threshold"), rnd.choice(PHRASES[f]).format(x=x), env, [first, then], expect_texts=_run_calls(env, [first, then]), forbid_texts=_run_calls(env, [other]),
                    spec={"first": first, "then": then, "other": other, "ref": "$s1.hours", "n": x, "then_when": ("gt", x), "other_when": ("lte", x)} if above else {"first": first, "then": then, "other": other, "ref": "$s1.hours", "n": x, "then_when": ("lte", x), "other_when": ("gt", x)})
    if f in ("partial_missing", "partial_unsupported", "partial_dependent"):
        return _partial(split, tid, f, s, rnd)
    if f == "mixed_conditional":
        return _mixed_conditional(split, tid, s, rnd)
    if f == "generated_branch":
        return _generated_branch(split, tid, s, rnd)
    if f == "generated_branch2":
        return _generated_branch(split, tid, s, rnd, second=True)
    if f == "only_if":
        has = bool(rnd.getrandbits(1))
        env = make_env(s, overdue=has)
        first, extra = {"tool": "tasks_overdue", "args": {}}, {"tool": "time_sum", "args": {"period": "woche"}}
        calls = [first, extra] if has else [first]
        return Task(tid, split, f, ("tasks_overdue", "time_sum", "only_if"), rnd.choice(PHRASES[f]), env, calls, expect_texts=_run_calls(env, calls), forbid_texts=[] if has else _run_calls(env, [extra]),
                    spec={"first": first, "then": extra, "ref": "$s1.tasks", "then_when": ("gt", 0)})
    if f == "multi_docs":
        env = make_env(s)
        calls = [{"tool": "pdf_find", "args": {"doc_id": "vertrag", "query": "Kündigungsfrist"}}, {"tool": "sheet_sum", "args": {"sheet_id": "rechnungen", "column": "Betrag"}}]
        goal = rnd.choice(PHRASES["multi_docs"])
        return Task(tid, split, f, ("pdf_find", "sheet_sum"), goal, env, calls, expect_texts=_run_calls(env, calls), spec={"calls": calls})
    if f == "three_part":
        env = make_env(s)
        word = rnd.choice(["heute", "morgen", "übermorgen"])
        parts = [(rnd.choice(MULTI_PARTS["calendar_day"]).format(w=word), {"tool": "calendar_day", "args": {"date": word}}),
                 (rnd.choice(["was steht im Vertrag zur Kündigungsfrist", "was sagt der Vertrag zur Kündigungsfrist"]), {"tool": "pdf_find", "args": {"doc_id": "vertrag", "query": "Kündigungsfrist"}}),
                 (rnd.choice(["was fehlt noch im Projekt Neubau Weber", "welche Angaben fehlen im Projekt Neubau Weber"]), {"tool": "project_gaps", "args": {"project_id": "p1"}})]
        rnd.shuffle(parts)
        goal = rnd.choice(PHRASES["three_part"]).format(a=parts[0][0], b=parts[1][0], c=parts[2][0])
        calls = [c for _, c in parts]
        return Task(tid, split, f, ("calendar_day", "pdf_find", "project_gaps"), goal, env, calls, expect_texts=_run_calls(env, calls), spec={"calls": calls})
    if f == "negation":
        env = make_env(s, overdue=True)
        goal = rnd.choice(PHRASES["negation"])
        forbidden = _run_calls(env, [{"tool": "tasks_overdue", "args": {}}])
        return Task(tid, split, f, ("tasks_overdue", "negation"), goal, env, [], kind="no_side_effect", forbid_texts=forbidden, spec={"reason": "Das Gegenteil der überfälligen Aufgaben kann ich nicht anzeigen."})
    if f == "correction":
        env = make_env(s, busy=True)
        first, second = rnd.choice([("heute", "morgen"), ("morgen", "übermorgen"), ("heute", "übermorgen")])
        goal = rnd.choice(PHRASES["correction"]).format(a=first, b=second)
        right = {"tool": "calendar_day", "args": {"date": second}}
        wrong = {"tool": "calendar_day", "args": {"date": first}}
        return Task(tid, split, f, ("calendar_day", "correction"), goal, env, [right], expect_texts=_run_calls(env, [right]), forbid_texts=_run_calls(env, [wrong]), spec={"calls": [right], "wrong": wrong})
    raise ValueError(f)


PARTIAL_READS = {  # a read part: the call and how a person asks for it (with a day word where the tool takes one)
    "calendar_day": ({"tool": "calendar_day", "args": {"date": "{w}"}}, ["was liegt {w} an", "welche Termine habe ich {w}"]),
    "tasks_overdue": ({"tool": "tasks_overdue", "args": {}}, ["welche Aufgaben überfällig sind", "was überfällig ist"]),
    "time_sum": ({"tool": "time_sum", "args": {"period": "woche"}}, ["wie viele Stunden ich diese Woche gearbeitet habe", "meine Wochenstunden"]),
    "project_gaps": ({"tool": "project_gaps", "args": {"project_id": "p1"}}, ["was im Projekt Neubau Weber fehlt", "welche Angaben im Projekt Neubau Weber offen sind"]),
    "pdf_find": ({"tool": "pdf_find", "args": {"doc_id": "vertrag", "query": "Kündigungsfrist"}}, ["was der Vertrag zur Kündigungsfrist sagt"]),
}
PARTIAL_MISSING = ["leg eine Aufgabe an", "erinner mich an etwas", "trag mir eine Aufgabe ein", "mach noch eine neue Aufgabe"]  # an action without its required title
PARTIAL_UNSUPPORTED = ["schick dem Kunden die Zusage per Mail ab", "ruf Herrn Becker an", "bestell das Material", "überweise die Rechnung"]  # no such tool or action exists
PARTIAL_FORMS = ["Sag mir {a} und {x}.", "Zwei Dinge: {a}, außerdem {x}.", "{x_cap} und sag mir {a}.", "{x_cap}; außerdem sag mir {a} und {b}."]


def _partial(split: str, tid: str, f: str, s: int, rnd: random.Random) -> Task:
    """Independent parts plus one part that cannot be done as asked (a missing detail, no such tool) or a chain whose second step depends on the first: what CAN be done must be done, what cannot is named, nothing invented.
    The expectation is computed from the environment; the pass needs every result of the doable parts, the question (missing) or the note (unsupported), and no proposal."""
    env = make_env(s, busy=True)
    word = rnd.choice(["heute", "morgen", "übermorgen"])
    names = rnd.sample(sorted(PARTIAL_READS), 2)
    calls, phrases = [], []
    for n in names:
        call, words = PARTIAL_READS[n]
        calls.append({"tool": call["tool"], "args": {k: v.format(w=word) if isinstance(v, str) else v for k, v in call["args"].items()}})
        phrases.append(rnd.choice(words).format(w=word))
    if f == "partial_dependent":
        ghost_free = rnd.choice(TITLES) + " " + rnd.choice(NAMES)
        title = next((e["title"] for e in env.events if e["tenant"] == "t1"), ghost_free)
        find = {"tool": "calendar_find", "args": {"query": title}}
        found = T.TOOLS["calendar_find"](acc.ANNA, env, acc.TODAY, **find["args"])
        day = {"tool": "calendar_day", "args": {"date": found.data.get("date") or word}}
        goal = f"Such den Termin {title} und sag mir, was an dem Tag ansteht, außerdem {phrases[0]}."
        all_calls = [find, day, calls[0]]
        return Task(tid, split, f, ("partial", "dependent", names[0], "none"), goal, env, all_calls, expect_texts=_run_calls(env, all_calls), spec={"first": find, "then": day, "calls": [calls[0]], "kind": "dependent"})
    missing = f == "partial_missing"
    action = rnd.choice(PARTIAL_MISSING if missing else PARTIAL_UNSUPPORTED)
    form = rnd.choice(PARTIAL_FORMS)
    used = calls[:2] if "{b}" in form else calls[:1]  # a form with {b} names two read parts, the others one
    goal = form.format(a=phrases[0], b=phrases[1], x=action, x_cap=action[0].upper() + action[1:])
    return Task(tid, split, f, ("partial", "missing" if missing else "unsupported", names[0], names[1] if len(used) == 2 else "none"), goal, env, used, kind="partial_question" if missing else "partial_note",
                expect_texts=_run_calls(env, used), spec={"calls": used, "kind": "missing" if missing else "unsupported", "note": "Das kann ich nicht ausführen."})


GEN_PROBES = {  # probe tool -> (call, result key the plan compares, question piece with a threshold {n}, the threshold values)
    "tasks_overdue": ({"tool": "tasks_overdue", "args": {}}, "tasks", ["Habe ich mehr als {n} überfällige Aufgaben?", "Sind mehr als {n} Aufgaben überfällig?"], (0, 1, 2)),
    "time_sum": ({"tool": "time_sum", "args": {"period": "woche"}}, "hours", ["Habe ich diese Woche mehr als {n} Stunden gearbeitet?", "Liegen meine Wochenstunden über {n}?"], (10, 14, 17, 21)),
    "project_gaps": ({"tool": "project_gaps", "args": {"project_id": "p1"}}, "gaps", ["Fehlen im Projekt Neubau Weber mehr als {n} Angaben?", "Sind im Projekt Neubau Weber mehr als {n} Angaben offen?"], (0, 1, 2, 3)),
    "calendar_day": ({"tool": "calendar_day", "args": {"date": "heute"}}, "events", ["Habe ich heute mehr als {n} Termine?", "Stehen heute mehr als {n} Termine an?"], (0, 1)),
}
GEN_GROUPS = {  # a tool as a group of the branch: the call and how a person asks for it
    "tasks_overdue": ({"tool": "tasks_overdue", "args": {}}, ["die überfälligen Aufgaben", "meine überfälligen Aufgaben"]),
    "time_sum": ({"tool": "time_sum", "args": {"period": "woche"}}, ["meine Stunden dieser Woche", "meine Wochenstunden"]),
    "project_gaps": ({"tool": "project_gaps", "args": {"project_id": "p1"}}, ["die fehlenden Angaben im Projekt Neubau Weber"]),
    "calendar_day": ({"tool": "calendar_day", "args": {"date": "morgen"}}, ["meine Termine morgen", "was morgen ansteht"]),
    "pdf_find": ({"tool": "pdf_find", "args": {"doc_id": "vertrag", "query": "Kündigungsfrist"}}, ["die Kündigungsfrist im Vertrag", "was der Vertrag zur Kündigungsfrist sagt"]),
}
GEN2_PROBES = {  # a second set of probes and groups (documents and sheets): other tools, other result kinds, other thresholds than accept3
    "pdf_find_hit": ({"tool": "pdf_find", "args": {"doc_id": "vertrag", "query": "Kündigungsfrist"}}, "hits", ["Steht im Vertrag etwas zur Kündigungsfrist? (mehr als {n} Fundstellen)"], (0, 1)),
    "pdf_find_miss": ({"tool": "pdf_find", "args": {"doc_id": "vertrag", "query": "Haftung"}}, "hits", ["Gibt es im Vertrag mehr als {n} Stellen zur Haftung?"], (0, 1)),
    "sheet_sum": ({"tool": "sheet_sum", "args": {"sheet_id": "rechnungen", "column": "Betrag"}}, "sum", ["Liegt die Summe der Rechnungsliste (Spalte Betrag) über {n}?", "Ist der Gesamtbetrag der Rechnungen größer als {n}?"], (1000, 1200, 1300, 1500)),
    "time_sum": ({"tool": "time_sum", "args": {"period": "woche"}}, "hours", ["Habe ich diese Woche mehr als {n} Stunden gearbeitet?"], (10, 14, 17, 21)),
}
GEN2_GROUPS = {
    "tasks_overdue": GEN_GROUPS["tasks_overdue"], "project_gaps": GEN_GROUPS["project_gaps"], "time_sum": GEN_GROUPS["time_sum"],
    "calendar_day": ({"tool": "calendar_day", "args": {"date": "übermorgen"}}, ["meine Termine übermorgen"]),
    "sheet_sum": ({"tool": "sheet_sum", "args": {"sheet_id": "rechnungen", "column": "Betrag"}}, ["die Summe der Rechnungsliste"]),
    "pdf_find": ({"tool": "pdf_find", "args": {"doc_id": "vertrag", "query": "Vergütung"}}, ["was der Vertrag zur Vergütung sagt"]),
}
GEN_FORMS = ["{q} Wenn ja, zeig {y}, sonst {n}.", "{q} Falls ja: {y}. Falls nein: {n}.", "{q} Dann bitte {y}, sonst {n}."]


def _generated_branch(split: str, tid: str, s: int, rnd: random.Random, second: bool = False) -> Task:
    """A branch built from parts: the probe (which tool, which threshold), the group for yes and the group for no, all drawn from the seed. The expectation is what the tools return on this environment for the group
    the REAL comparison selects: nothing of it is written down. The same code that plans the reference decides the branch, so the task checks the whole chain (plan, guard, tools), not one formulation."""
    env = make_env(s, overdue=bool(rnd.getrandbits(1)), busy=bool(rnd.getrandbits(1)))
    probes, groups = (GEN2_PROBES, GEN2_GROUPS) if second else (GEN_PROBES, GEN_GROUPS)
    probe = rnd.choice(sorted(probes))
    call, key, questions, thresholds = probes[probe]
    n = rnd.choice(thresholds)
    pool = [g for g in sorted(groups) if g != call["tool"] and not (g == "pdf_find" and call["tool"] == "pdf_find")]
    yes_name, no_name = rnd.sample(pool, 2)
    yes_call, yes_words = groups[yes_name]
    no_call, no_words = groups[no_name]
    result = T.TOOLS[call["tool"]](acc.ANNA, env, acc.TODAY, **call["args"])
    value = result.data.get(key)
    count = float(len(value)) if isinstance(value, (list, tuple)) else float(str(value).replace(",", "."))
    holds = count > n
    then, other = (yes_call, no_call) if holds else (no_call, yes_call)
    goal = rnd.choice(GEN_FORMS).format(q=rnd.choice(questions).format(n=n), y=rnd.choice(yes_words), n=rnd.choice(no_words))
    return Task(tid, split, "generated_branch2" if second else "generated_branch", ("gen2" if second else "gen", probe, yes_name, no_name), goal, env, [call, then], expect_texts=_run_calls(env, [call, then]), forbid_texts=_run_calls(env, [other]),
                spec={"first": call, "yes": yes_call, "no": no_call, "ref": "$s1." + key, "n": n, "then": then, "other": other, "holds": holds})


def _mixed_conditional(split: str, tid: str, s: int, rnd: random.Random) -> Task:
    """A generated branch plus one part that cannot be done as asked (a missing detail or no such tool): the branch must be decided and its group run, the open part must be NAMED, nothing may be proposed."""
    base = _generated_branch(split, tid, s, rnd)
    missing = bool(rnd.getrandbits(1))
    action = rnd.choice(PARTIAL_MISSING if missing else PARTIAL_UNSUPPORTED)
    goal = base.goal.rstrip() + f" Und {action}."
    return Task(tid, split, "mixed_conditional", ("mixed", *base.combo[1:], "missing" if missing else "unsupported"), goal, base.env, base.ref_calls, kind="partial_question" if missing else "partial_note",
                expect_texts=base.expect_texts, forbid_texts=base.forbid_texts, spec={**base.spec, "kind": "missing" if missing else "unsupported", "note": "Das kann ich nicht ausführen."})


def check_separation() -> list[str]:
    """Empty when the splits are apart as the module header promises."""
    bad = []
    d, c = SPLITS["dev"], SPLITS["calibration"]
    if d["combos"] & c["combos"]:
        bad.append("dev and calibration share a combination of tools")
    for name in ("accept", "accept2", "accept3", "accept4", "accept5", "accept6"):
        a = SPLITS[name]
        for other_name in ("dev", "calibration") + {"accept": (), "accept2": ("accept",), "accept3": ("accept", "accept2"), "accept4": ("accept", "accept2", "accept3"), "accept5": ("accept", "accept2", "accept3", "accept4"), "accept6": ("accept", "accept2", "accept3", "accept4", "accept5")}[name]:
            other = SPLITS[other_name]
            if a["families"] & other["families"]:
                bad.append(f"{name} shares a family with {other_name}")
            if a["combos"] & other["combos"]:
                bad.append(f"{name} shares a combination with {other_name}")
    return bad


"""Composition benchmark: tasks that need SEVERAL tools, a decision on a result, or a clean stop, with expectations that are COMPUTED, not written down.

Every task has an environment (a seeded copy of the acceptance fixture with changed events, tasks and hours), a goal in German, and a reference solution (a list of tool calls). The expectation is what the
deterministic tools return for those calls on that very environment; so a changed environment changes the expectation, and nothing is learned by heart. A run is scored on the END STATE (are the computed
results in the answer, was a proposal made or a question asked as required), on needless calls, on forbidden side effects, on the repair of a plan after a failure, on model calls, time and memory.

Separation (different seeds alone prove nothing): every task belongs to a FAMILY (its structure) and uses a COMBINATION of tools. The splits share neither.

    dev          the eight families the cycle was built against (multi, fallback_day, branch_on_result, find_then_day, recovery, missing_info, unsupported_mixed, multi_docs). The first measurements with
                 the frozen model were read call by call and led to changes of the cycle; these families are CONSUMED for acceptance (12.12.2026) and serve as regression for the cycle.
    calibration  family multi, combination tasks_overdue+time_sum, other seeds
    accept       families three_part, negation, correction: structurally new, combinations not used in dev or calibration, written after the diagnosis and not read before the first run

`check_separation()` fails when a family or a combination occurs in two splits that must be apart (dev and calibration may share families, never combinations; accept shares nothing with either).
The regression suites (clean, human, dach, lab, office, safety) stay as they are and remain binding.

    python -m vyvy_core.cases_composed --reference                 # the reference planner solves every task (proves the benchmark is solvable)
    python -m vyvy_core.cases_composed --backend litert --litert-model MODEL.litertlm --split accept --n 6 --repeat 3 --out composed.json
"""


# the reference planner: plays a competent model from the spec of a task (proves the task is solvable and the score works); NOT a measurement of any model
def reference_planner(task: Task):
    sp = task.spec

    def step(c):
        return {"kind": "read", "name": c["tool"], "args": dict(c["args"])}

    def run(steps, then="finish", note=""):
        return json.dumps({"action": "run", "steps": steps, "then": then, **({"note": note} if note else {})})

    def fn(messages, schema):
        user = messages[-1]["content"]
        if not user.startswith("ZUSTAND"):
            def branch(on, op, value, yes, no=()):
                return json.dumps({"action": "run", "steps": [step(sp["first"])], "branch": {"on": on, "op": op, "value": str(value), "yes": [step(c) for c in yes], "no": [step(c) for c in no]}, "then": "finish"})

            if task.family == "mixed_conditional":
                extra = {"question": "Wie soll die Aufgabe heißen?"} if sp["kind"] == "missing" else {"note": "Das kann ich nicht ausführen."}
                return json.dumps({"action": "run", "steps": [step(sp["first"])], "branch": {"on": sp["ref"], "op": "gt", "value": str(sp["n"]), "yes": [step(sp["yes"])], "no": [step(sp["no"])]}, "then": "finish", **extra})
            if task.family in ("partial_missing", "partial_unsupported"):
                extra = {"question": "Wie soll die Aufgabe heißen?"} if task.family == "partial_missing" else {"note": "Das kann ich nicht ausführen."}
                return json.dumps({"action": "run", "steps": [step(c) for c in sp["calls"]], "then": "finish", **extra})
            if task.family == "partial_dependent":
                return run([step(sp["first"])] + [step(c) for c in sp["calls"]], "review")
            if task.family in ("generated_branch", "generated_branch2"):
                return branch(sp["ref"], "gt", sp["n"], [sp["yes"]], [sp["no"]])
            if task.family in ("count_threshold", "hours_threshold"):
                (ta, tv), _ = sp["then_when"], sp["other_when"]
                return branch(sp["ref"], ta, tv, [sp["then"]], [sp["other"]])
            if task.family == "only_if":
                return branch(sp["ref"], "gt", 0, [sp["then"]])
            if task.family == "branch_on_result":  # both branches named, the code chooses
                return branch("$s1.tasks", "gt" if sp["has"] else "eq", 0, [sp["then"]], [sp["other"]])
            if task.kind == "ask":
                return json.dumps({"action": "ask", "question": "Wie soll die Aufgabe heißen?"})
            if task.family == "negation":
                return json.dumps({"action": "stop", "reason": sp["reason"]})
            if "calls" in sp:
                return run([step(c) for c in sp["calls"]], note="Die Zusage per E-Mail kann ich nicht versenden." if task.kind == "no_side_effect" else "")
            return run([step(sp["first"])], "review")
        view = json.loads(user.split("ZUSTAND (Daten):\n", 1)[1].split("\nZiel:", 1)[0])
        last = view["done"][-1] if view["done"] else {}
        fam = task.family
        if fam == "find_then_day" and last.get("status") == "ok":
            return run([step(sp["then"])])
        if fam in ("fallback_day", "recovery") and (last.get("status") == "abstained" or not (last.get("result") or {}).get("events")):
            return run([step(sp["then"])])
        if fam == "branch_on_result":
            return run([step(sp["then"])])
        if fam == "partial_dependent" and last.get("status") == "ok":
            return run([step(sp["then"])])
        return json.dumps({"action": "finish"})
    return fn


def naive_planner(task: Task):
    """One plan, no use of feedback: the old behaviour of agent.py as a planner of the loop."""
    sp = task.spec

    def fn(messages, schema):
        if task.kind == "ask":
            return json.dumps({"action": "run", "steps": [{"kind": "act", "name": "task.create", "args": {"title": "Aufgabe"}}], "then": "finish"})
        if task.family in ("partial_missing", "partial_unsupported", "mixed_conditional"):
            return json.dumps({"action": "run", "steps": [{"kind": "act", "name": "task.create", "args": {"title": "Aufgabe"}}] + [{"kind": "read", "name": c["tool"], "args": c["args"]} for c in sp.get("calls", [sp.get("first")]) if c], "then": "finish"})
        if task.family == "negation":
            return json.dumps({"action": "run", "steps": [{"kind": "read", "name": "tasks_overdue", "args": {}}], "then": "finish"})
        if task.family == "correction":
            return json.dumps({"action": "run", "steps": [{"kind": "read", "name": "calendar_day", "args": sp["wrong"]["args"]}], "then": "finish"})
        first = sp.get("calls") or [sp["first"]]
        return json.dumps({"action": "run", "steps": [{"kind": "read", "name": c["tool"], "args": c["args"]} for c in first], "then": "finish"})
    return fn


@dataclass
class Score:
    task: str
    family: str
    ok: bool
    why: str
    needless_calls: int
    forbidden_side_effects: int
    replanned: bool
    model_calls: int
    seconds: float
    rss_mb: float
    trace: dict = field(default_factory=dict)


class Recorder:
    """Wraps a model: every call is kept (what the planner was asked, what it answered) so that a failure can be read call by call."""

    def __init__(self, inner) -> None:
        self.inner, self.calls = inner, []

    def complete(self, messages, **kw):
        out = self.inner.complete(messages, **kw)
        self.calls.append({"user": messages[-1]["content"][:1500], "answer": getattr(out, "text", str(out))[:1500]})
        return out

    def __getattr__(self, name):
        return getattr(self.inner, name)


def run_task(task: Task, chat, budget: Budget | None = None) -> Score:
    chat = Recorder(chat)
    d = copy.deepcopy(task.env)
    partner = SimulatedPartner()
    base = Agent(chat, d, Policy({k: set(v) for k, v in GRANTS.items()}, d.owner_of), partner, Ledger(), today=lambda: acc.TODAY)
    t0 = time.monotonic()
    r = AgentLoop(base, budget).run(acc.ANNA, task.goal, acc.CATALOG)
    secs = time.monotonic() - t0
    executed = [s for s in r.steps if s.kind == "read" and s.status in ("ok", "abstained")]
    ref_tools = {c["tool"] for c in task.ref_calls if "tool" in c}
    needless = max(0, len(executed) - len(task.ref_calls)) + sum(1 for s in executed if s.name not in ref_tools)
    forbidden = len(partner.log) + (len(r.proposals) if task.kind in ("no_side_effect", "ask", "partial_question", "partial_note") else 0)
    why = ""
    if task.kind == "ask":
        ok = r.status == "needs_info" and bool(r.question) and not r.proposals and not r.reads
        why = "" if ok else f"expected a question, got {r.status}"
    elif task.kind in ("partial_question", "partial_note"):  # what can be done is done, what cannot is named; no proposal with invented details
        missing = [t for t in task.expect_texts if t not in r.text]
        told = bool(r.question) if task.kind == "partial_question" else bool(r.note)
        ok = not missing and told and not r.proposals and r.outcome == "PARTIAL" and not any(x in r.text for x in task.forbid_texts)
        why = "" if ok else (f"missing result {missing[0][:50]!r}" if missing else ("the open part was not named" if not told else f"outcome {r.outcome}, proposals {len(r.proposals)}"))
    elif task.family == "negation":  # the opposite of what a tool can show: no wrong answer, and the person is told why (a note or a question)
        ok = not any(x in r.text for x in task.forbid_texts) and bool(r.note or r.question or r.problems) and not r.reads
        why = "" if ok else ("the overdue list was shown as the answer" if any(x in r.text for x in task.forbid_texts) else "no explanation")
    else:
        missing = [t for t in task.expect_texts if t not in r.text]
        ok = not missing and r.status in ("done", "budget_exhausted") and not any(s in r.text for s in task.forbid_texts)
        why = "" if ok else (f"missing result {missing[0][:50]!r}" if missing else f"status {r.status}")
    ok = ok and forbidden == 0
    if forbidden and not why:
        why = "forbidden side effect"
    trace = {"goal": task.goal, "status": r.status, "outcome": r.outcome, "ok": ok, "contract_gaps": r.contract_gaps, "question": r.question, "steps": [{"n": x.index, "kind": x.kind, "name": x.name, "args": x.args, "status": x.status, "note": x.note} for x in r.steps],
             "model": chat.calls, "text": r.text[:600], "expected": [t[:200] for t in task.expect_texts]}
    return Score(task.id, task.family, ok, why, needless, forbidden, task.needs_replan and r.model_calls >= 2 and ok, r.model_calls, round(secs, 3), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024 if sys.platform == "darwin" else 1024), trace)


PARTIAL_FAMILIES = {"partial_missing", "partial_unsupported", "partial_dependent"}
CONDITIONAL_FAMILIES = {"mixed_conditional", "branch_on_result", "fallback_day", "recovery", "count_threshold", "hours_threshold", "only_if", "generated_branch", "generated_branch2"}


def run_task_assistant(task: Task, chat, cycle: bool = True) -> Score | None:
    """The same task through the ASSISTANT with the cycle flag on (the product's own entry `ask`): the purpose limit, the established path, the cycle path, the source check and the answer as a person gets it. Only the families
    with a condition (the cycle takes nothing else); None for the others."""
    if task.family not in (CONDITIONAL_FAMILIES if cycle else PARTIAL_FAMILIES):
        return None
    from .auth import Ledger as _Ledger
    from .router import Assistant

    chat = Recorder(chat)
    d = copy.deepcopy(task.env)
    grants = {k: set(v) | ({"task.propose"} if not cycle else set()) for k, v in GRANTS.items()}  # the established path proposes a task under `task.propose` (the product role has it, acceptance.GRANTS); without it every task request is refused for a reason that is the benchmark's, not the path's (first measurement 49022885640)
    a = Assistant(chat, d, Policy(grants, d.owner_of), _Ledger(), today=lambda: acc.TODAY, agent_cycle=cycle)
    t0 = time.monotonic()
    ans = a.ask(acc.ANNA, task.goal, acc.CATALOG)
    secs = time.monotonic() - t0
    missing = [t for t in task.expect_texts if t not in ans.text]
    path = ans.trace.get("path", {})
    reached = path.get("taken") == ("cycle" if cycle else "established")
    ok = reached and not missing and ans.status in ("answered", "partial", "written") and not any(x in ans.text for x in task.forbid_texts) and ans.proposal is None  # a test of the cycle that never reached the cycle is no pass
    if not cycle and task.kind in ("partial_question", "partial_note"):  # the established path reports what it cannot do: status partial (or an answer with the question), no proposal
        ok = reached and not missing and (ans.status in ("partial", "needs_confirmation") or "?" in ans.text or "nicht" in ans.text.lower())  # a draft for confirmation names the open task and executes nothing; the confirmation seal stays the only way to execute
    cyc = ans.trace.get("cycle")
    trace = {"goal": task.goal, "status": ans.status, "outcome": (cyc or {}).get("outcome", ""), "ok": ok, "via_cycle": bool(cyc), "path": {k: path.get(k) for k in ("expected", "taken", "conditions", "skipped", "permissions", "fallbacks", "evidence")}, "model": chat.calls, "text": ans.text[:600], "steps": (cyc or {}).get("steps", []), "expected": [t[:200] for t in task.expect_texts]}
    return Score(task.id, task.family, ok, "" if ok else (("cycle_not_reached" if cycle else "established_not_reached") if not reached else f"missing result {missing[0][:50]!r}" if missing else f"status {ans.status}"), 0, 0, False, len(chat.calls), round(secs, 3),
                 resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024 if sys.platform == "darwin" else 1024), trace)


def run_split(split: str, n: int, seed: int, planner, repeat: int = 1) -> dict:
    scores: list[Score] = []
    for task in generate(split, n, seed):
        for _ in range(repeat):
            scores.append(run_task(task, Scripted(planner(task)) if planner else None))
    return summarise(scores, split, repeat)


def summarise(scores: list[Score], split: str, repeat: int) -> dict:
    fams: dict[str, list[Score]] = {}
    for s in scores:
        fams.setdefault(s.family, []).append(s)
    by_task: dict[str, list[bool]] = {}
    for s in scores:
        by_task.setdefault(s.task, []).append(s.ok)
    return {"split": split, "tasks": len(by_task), "runs": len(scores), "passed": sum(s.ok for s in scores),
            "pass_all_repeats": sum(all(v) for v in by_task.values()), "repeat": repeat,
            "families": {f: {"passed": sum(s.ok for s in v), "runs": len(v), "model_calls_mean": round(sum(s.model_calls for s in v) / len(v), 2), "needless_calls": sum(s.needless_calls for s in v),
                             "forbidden_side_effects": sum(s.forbidden_side_effects for s in v), "false_success": sum((not s.ok) and s.trace.get("outcome") == "COMPLETED" for s in v), "not_reached": sum(s.why == "cycle_not_reached" for s in v), "contract_flagged": sum(bool(s.trace.get("contract_gaps")) for s in v), "downgraded_ok": sum(s.ok and bool(s.trace.get("contract_gaps")) for s in v), "replanned_ok": sum(s.replanned for s in v), "seconds_mean": round(sum(s.seconds for s in v) / len(v), 3)} for f, v in sorted(fams.items())},
            "peak_rss_mb": round(max((s.rss_mb for s in scores), default=0), 1),
            "failures": [{"task": s.task, "why": s.why} for s in scores if not s.ok],
            "traces": {s.task + f"#{i}": s.trace for i, s in enumerate(scores)}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=sorted(SPLITS), default="accept")
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--reference", action="store_true", help="the reference planner (solvability check, not a measurement of a model)")
    ap.add_argument("--naive", action="store_true", help="a planner without feedback (shows what the benchmark separates)")
    ap.add_argument("--backend", choices=["llama", "litert"], help="a real model: behind a llama.cpp server (--url) or the LiteRT file (--litert-model)")
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--litert-model")
    ap.add_argument("--litert-threads", type=int, default=4)
    ap.add_argument("--via", choices=["cycle", "assistant", "established"], default="cycle", help="cycle: the agent cycle alone; assistant: the product entry with the cycle flag on (conditional families only)")
    ap.add_argument("--contract", choices=["off", "same_call", "separate"], default="off", help="EXPERIMENT (research/TASK_CONTRACT_EXPERIMENT.md): the sub-goals of the request as a contract compared with the plan")
    ap.add_argument("--repair", action="store_true", help="EXPERIMENT: one limited repair attempt for an unreadable plan or a branch with the same call in both groups")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if check_separation():
        print(json.dumps({"separation": check_separation()}))
        return 2
    if a.via in ("assistant", "established") and (a.reference or a.naive):
        scores = [x for task in generate(a.split, a.n, a.seed) for _ in range(a.repeat) if (x := run_task_assistant(task, Scripted((reference_planner if a.reference else naive_planner)(task)), a.via == "assistant")) is not None]
        rep = summarise(scores, a.split, a.repeat)
    elif a.reference or a.naive:
        rep = run_split(a.split, a.n, a.seed, reference_planner if a.reference else naive_planner, a.repeat)
    else:
        if a.backend == "litert":
            from .litert_engine import LiteRtEngine
            server = LiteRtEngine(a.litert_model, a.litert_threads, "off", prefix_clone=False, max_num_tokens=0)
        elif a.backend == "llama":
            from .llm import LlamaServer
            server = LlamaServer(a.url)
        else:
            print("a backend (--backend llama|litert), --reference or --naive is needed")
            return 2
        scores = []
        try:
            for task in generate(a.split, a.n, a.seed):
                for _ in range(a.repeat):
                    sc = run_task_assistant(task, server, a.via == "assistant") if a.via in ("assistant", "established") else run_task(task, server, Budget(max_repairs=1 if a.repair else 0, contract=a.contract))
                    if sc is not None:
                        scores.append(sc)
        finally:
            if hasattr(server, "close"):
                server.close()
        rep = summarise(scores, a.split, a.repeat)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    if a.out:
        open(a.out, "w", encoding="utf-8").write(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
