"""One turn of a conversation, the same in the product, the personal lab and the tests.

Why this module exists (parity finding 17.12.2026): the sequence "memory command, time and source questions, general problem solver first, established router as fallback, honest message for an unconnected
source, the conversation the solver sees next time" stood only in tools/cloud_lab.py. The product entry (`python -m vyvy_core.product chat`) called the old router alone, which solves about one task in ten
of the suite where the solver with the router behind it solves more than eight in ten: the lab measured a path the product did not run. Now both call `antworte`.

The guards stay where they were and come first on every path: the purpose check (ai_act) before the solver, the identity and authorization checks inside the guarded data tool, the confirmation of every action
by the person. This module adds no rule of its own and no model call: it decides only the ORDER of the existing paths.

Modes:
  "zentral"    – the general solver answers first; the established router answers what the solver could not (data of the person are read by the solver through the router as a tool);
  "ergaenzend" – the router answers first, the solver tries after an honest "cannot" of the router (never after a decline by a guard);
  "aus"        – the router alone (the release scope as it was; the default of the product until the independent acceptance says otherwise).
"""

from __future__ import annotations

import re
from typing import Callable

from . import gedaechtnis as G
from . import startkontext
from . import tools as T
from .router import Answer, Assistant

_SCHREIBT = re.compile(r"(?i)^\W*(?:bitte\s+)?(?:schreib|formulier|verfass|entwirf|entwerf|setz)\w*")  # "Schreibe eine Erinnerung an einen Kunden …" is a text to write, no reminder for the person
MODI = ("zentral", "ergaenzend", "aus")


def antworte(assistant: Assistant, who, utterance: str, catalog: dict, *, modus: str = "aus", web: bool = False, gedaechtnis=None, lernen: bool = False, nativ: bool = False, abbruch=None,
             verlauf: list | None = None, melde=None, frist: float | None = None, fehlende_quelle: Callable[[str], str] | None = None, rueckfall: bool = False, start: dict | None = None) -> Answer:
    """The answer to one utterance. `verlauf` is the list of the conversation the solver reads next time (the caller keeps it; this function appends the turn); `gedaechtnis` the person's memory (used only with
    `lernen`, the person's consent); `rueckfall=True` lets the router answer behind a solver that found no checked answer (off by default: measured 17.12.2026, it added no solved task and sometimes a confident wrong one, e.g. the sum of a whole column for one department); `fehlende_quelle(tool)` names a source that is not connected ("Ein Kalender"), so that "no appointments" is never said about a calendar that does not exist."""
    if modus not in MODI:
        raise ValueError(f"Modus: {', '.join(MODI)}")
    verlauf = verlauf if verlauf is not None else []
    befehl = G.befehl(gedaechtnis, who, utterance, lernen) if gedaechtnis is not None else None  # deterministic control of the memory, no model
    nur_system = befehl is not None or T.system_question(utterance) in ("clock", "source")  # date, time and the origin of the last answer need no model
    if modus != "aus" and not _SCHREIBT.match(utterance) and (T.reminder_intent(utterance) or T.action_intent(utterance) == "nicht_unterstuetzt"):  # a task to create, a note, a mail to send or an entry to make: the established path alone (proposal, confirmation, ledger, honest "I send nothing"); the solver never answers an act, it would claim it ("Ich habe die Aufgabe notiert", live 17.12.2026)
        nur_system, modus = True, "aus"
    elif modus != "aus" and not nur_system and (T.fast_route(utterance, assistant.today()) or {}).get("tool") in T.TOOLS:  # the words alone name the tool (calendar of a day, overdue tasks, hours): the guarded path answers without a model call and without a detour through the solver
        nur_system, modus = True, "aus"
    erinnerung = startkontext.zusammenfuehren(start, gedaechtnis.erinnere(who, utterance) if (gedaechtnis is not None and lernen) else None, utterance)  # the prepared session context (host, first start) and, with consent, the memory
    z, versucht = None, False
    if modus == "zentral" and not nur_system:
        z = assistant.kern(who, utterance, catalog, web, erinnerung, True, nativ, abbruch, verlauf, melde, frist=frist)
        versucht = z is not None
    if z is not None and z.status == "answered":
        a, tool = z, "kern"
    elif z is not None and not rueckfall:  # the solver ran and found no checked answer: what it found is the answer, the router does not run behind it (a measurement: does the fallback add anything?)
        a, tool = z, "kern"
    else:
        a = Answer("answered", befehl, trace={"route": {"tool": "none"}, "tool": "gedaechtnis"}) if befehl is not None else assistant.ask(who, utterance, catalog)
        tool = (a.trace.get("route") or {}).get("tool") or a.trace.get("tool") or ""
    fehlt = fehlende_quelle(tool) if fehlende_quelle else ""
    if modus != "aus" and not nur_system and (fehlt or assistant.kern_allowed(a)) and not assistant.guard_declined(a):  # what the established path cannot, never after a decline by a guard
        if fehlt:
            assistant.history = assistant.history[:-1]
        k = z if z is not None else assistant.kern(who, utterance, catalog, web, erinnerung, False, nativ, abbruch, verlauf, frist=frist)  # a solver that already ran is used, never run twice
        versucht = versucht or k is not None
        if k is not None and (k.status == "answered" or a.status == "abstained"):  # a checked answer; or what was found and why not more instead of a standard "no data"
            a, fehlt = k, ""
    if fehlt:
        assistant.history = assistant.history[:-1]  # the answer of the engine is not what the person sees: it must not become the "last answer" of a follow-up
        a = Answer("abstained", f"{fehlt} ist nicht verbunden, deshalb kann ich dazu nichts sagen.", trace={"route": {"tool": "none"}, "unconnected": fehlt})
    verlauf.extend([{"role": "user", "content": utterance}, {"role": "assistant", "content": a.text[:800]}])
    a.trace["kern_versucht"] = versucht
    return a
