"""Defined actions on the partner application: the only things the agent can DO.

Each action is a catalogue entry with a strict argument schema, a risk class, the authorisation name, a text that shows the person exactly what will happen, and whether it can be
undone. The model never calls the application: it proposes catalogue actions with plain arguments; the code validates them against the schema, authorises them, shows them, and
runs them only after the person confirmed exactly the shown data (re-authorised right before execution, executed at most once; see auth.py).

Risk classes: read (no confirmation), draft (produces text for the person, changes nothing), write (confirmation of the exact data), irreversible (confirmation with a separate
explicit acknowledgement). Unknown actions, unknown fields, wrong types and extra fields are refused, never repaired.

The partner application implements `PartnerActions`; the catalogue names the contract. A simulator for tests ships here.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Callable, Protocol

from .auth import Identity


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # str, date, time, int, decimal, id, email
    required: bool = True
    max_len: int = 400


@dataclass(frozen=True)
class ActionSpec:
    name: str
    risk: str  # read, draft, write, irreversible
    authorisation: str
    fields: tuple[Field, ...]
    describe: Callable[[dict], str]
    reversible: bool = True


def _d(a: dict) -> str:
    return ", ".join(f"{k}: {v}" for k, v in a.items() if v not in (None, ""))


CATALOGUE: dict[str, ActionSpec] = {s.name: s for s in [
    ActionSpec("task.create", "write", "task.create", (Field("title", "str"), Field("due", "date", False), Field("person", "str", False), Field("project", "id", False)),
               lambda a: f"Aufgabe anlegen ({_d(a)})"),
    ActionSpec("appointment.create", "write", "appointment.create", (Field("title", "str"), Field("date", "date"), Field("start", "time"), Field("end", "time", False), Field("room", "str", False), Field("attendees", "str", False)),
               lambda a: f"Termin anlegen ({_d(a)})"),
    ActionSpec("timer.start", "write", "time.write", (Field("project", "id"), Field("note", "str", False)), lambda a: f"Zeitmessung starten ({_d(a)})"),
    ActionSpec("timer.stop", "write", "time.write", (), lambda a: "Laufende Zeitmessung beenden"),
    ActionSpec("contact.create", "write", "contact.create", (Field("name", "str"), Field("email", "email", False), Field("phone", "str", False), Field("company", "str", False)), lambda a: f"Kontakt anlegen ({_d(a)})"),
    ActionSpec("project.note", "write", "project.write", (Field("project", "id"), Field("text", "str", True, 2000)), lambda a: f"Notiz zum Projekt {a.get('project')} speichern"),
    ActionSpec("mail.draft", "draft", "mail.draft", (Field("to", "email"), Field("subject", "str"), Field("body", "str", True, 6000)), lambda a: f"Antwortentwurf an {a.get('to')} im Antwortfenster ablegen"),
    ActionSpec("mail.send", "irreversible", "mail.send", (Field("to", "email"), Field("subject", "str"), Field("body", "str", True, 6000)), lambda a: f"E-Mail an {a.get('to')} SENDEN: „{a.get('subject')}“", reversible=False),
    ActionSpec("task.complete", "write", "task.write", (Field("task_id", "id"),), lambda a: f"Aufgabe {a.get('task_id')} als erledigt markieren"),
]}


class ValidationError(ValueError):
    pass


def validate(action: str, args: dict) -> dict:
    """Strict: exact fields, right types, no extras. Returns the normalised arguments or raises ValidationError with the reason."""
    spec = CATALOGUE.get(action)
    if spec is None:
        raise ValidationError(f"unknown action '{action}'")
    known = {f.name for f in spec.fields}
    extra = sorted(set(args) - known)
    if extra:
        raise ValidationError(f"unknown fields for {action}: {', '.join(extra)}")
    out: dict = {}
    for f in spec.fields:
        v = args.get(f.name)
        if v in (None, ""):
            if f.required:
                raise ValidationError(f"{action}: field '{f.name}' is required")
            continue
        if not isinstance(v, str) or len(v) > f.max_len:
            raise ValidationError(f"{action}.{f.name}: text expected, at most {f.max_len} characters")
        if f.kind == "date":
            try:
                v = dt.date.fromisoformat(v).isoformat()
            except ValueError:
                raise ValidationError(f"{action}.{f.name}: date must be YYYY-MM-DD") from None
        elif f.kind == "time" and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValidationError(f"{action}.{f.name}: time must be HH:MM")
        elif f.kind == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValidationError(f"{action}.{f.name}: not an e-mail address")
        elif f.kind == "id" and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", v):
            raise ValidationError(f"{action}.{f.name}: not a valid identifier")
        out[f.name] = v
    return out


class PartnerActions(Protocol):
    def perform(self, who: Identity, action: str, args: dict) -> dict: ...
    def status(self, who: Identity, action: str, args: dict) -> dict | None: ...  # what really happened, after an unclear outcome


@dataclass
class SimulatedPartner:
    """Stand-in for the partner application in tests: records what was done."""

    log: list[dict] = field(default_factory=list)
    fail_with_timeout_once: bool = False

    def perform(self, who: Identity, action: str, args: dict) -> dict:
        if self.fail_with_timeout_once:
            self.fail_with_timeout_once = False
            self.log.append({"who": who.user, "tenant": who.tenant, "action": action, "args": args, "committed": True})  # the effect happened, the answer got lost
            raise TimeoutError
        self.log.append({"who": who.user, "tenant": who.tenant, "action": action, "args": args, "committed": True})
        return {"status": "done", "action": action, "id": f"{action}-{len(self.log)}"}

    def status(self, who: Identity, action: str, args: dict) -> dict | None:
        for e in self.log:
            if (e["who"], e["tenant"], e["action"], e["args"]) == (who.user, who.tenant, action, args):
                return {"status": "done", "action": action, "id": f"{action}-{self.log.index(e) + 1}"}
        return None
