"""Structured state of a conversation (P0-004): what the dialogue has established, kept as facts, apart from the words that said it.

Language interpretation (is this a correction? does this word name a person? which date is meant?) stays in the engine's readers (tools.py, router.py). The state holds only their RESULTS, so a later turn
works on facts and not on the earlier wording:

  turns          the person's own earlier words (purpose check of a follow-up), the last six
  history        the answered requests: tool and route of each (follow-ups change ONE thing of the last)
  objects        objects that were talked about, in order: {kind, id, turn} ("die andere" means one that is not in this list)
  drafts         task drafts that are not confirmed: title, due, person, status (proposed, closed), and which fields are still open
  open_info      what is still missing for a draft ({draft, field}) until a later turn supplies it or the person starts another request
  corrections    every changed value: {turn, field, old, new}; a value supplied for the first time is NOT a correction
  contradictions facts that exclude each other in the data the person asked about: {turn, field, values}
  subtasks       the concerns of a compound request and how each ended
  focus_person   another person the conversation reached for and was refused (a pronoun points at that person, never at the own data)

The state belongs to ONE identity with ONE set of roles (guard.py): another identity starts an empty one.
"""

from __future__ import annotations

from dataclasses import dataclass, field

DRAFT_FIELDS = ("due", "person")  # what a task draft may still lack


@dataclass
class TaskDraft:
    title: str
    due: str | None = None
    person: str | None = None
    status: str = "proposed"  # proposed | closed
    turn: int = 0

    def args(self) -> dict:
        return {"title": self.title, "due": self.due, "person": self.person}

    def missing(self) -> list[str]:
        return [f for f in DRAFT_FIELDS if not getattr(self, f)]


@dataclass
class ConversationState:
    turns: list[str] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    objects: list[dict] = field(default_factory=list)
    drafts: list[TaskDraft] = field(default_factory=list)
    open_info: list[dict] = field(default_factory=list)
    corrections: list[dict] = field(default_factory=list)
    contradictions: list[dict] = field(default_factory=list)
    subtasks: list[dict] = field(default_factory=list)
    clarifications: list[dict] = field(default_factory=list)
    focus_person: str | None = None
    chat_log: list[tuple[str, str]] = field(default_factory=list)  # free chat only: what the person asked and what was answered, bound to this identity like everything else of the state
    turn: int = 0

    # ---- drafts -------------------------------------------------------------------------------------------------------------------------------------------------------------------
    def active_draft(self) -> TaskDraft | None:
        """The draft the person is working on: the last answered request was this draft (another request in between ends the work on it)."""
        if self.history and self.history[-1].get("proposal") and self.drafts and self.drafts[-1].status == "proposed":
            return self.drafts[-1]
        return None

    def open_draft(self, proposal: dict) -> TaskDraft:
        a = proposal.get("args", {})
        for d in self.drafts:
            d.status = "closed"
        draft = TaskDraft(str(a.get("title", "")), a.get("due"), a.get("person"), turn=self.turn)
        self.drafts.append(draft)
        self._sync_open_info(draft)
        return draft

    def _sync_open_info(self, draft: TaskDraft) -> None:
        self.open_info = [i for i in self.open_info if i["draft"] != len(self.drafts) - 1 or i["field"] in draft.missing()]
        have = {(i["draft"], i["field"]) for i in self.open_info}
        for f in draft.missing():
            if (len(self.drafts) - 1, f) not in have:
                self.open_info.append({"draft": len(self.drafts) - 1, "field": f, "since_turn": self.turn})

    def set_field(self, draft: TaskDraft, name: str, value: str) -> str:
        """'supplied' (the field was open), 'corrected' (a value was replaced: recorded), or 'unchanged'."""
        old = getattr(draft, name)
        if old == value:
            return "unchanged"
        setattr(draft, name, value)
        draft.turn = self.turn
        self._sync_open_info(draft)
        if old:
            self.corrections.append({"turn": self.turn, "field": name, "old": old, "new": value})
            return "corrected"
        return "supplied"

    # ---- a question the engine asked (which of several dates is the deadline?) --------------------------------------------------------------------------------------------
    def open_clarification(self, clarify: dict) -> None:
        self.clarifications.append({**clarify, "turn": self.turn, "status": "open"})
        if clarify.get("kind") == "contradiction":
            self.note_contradiction(clarify["field"], clarify.get("options", []))

    def pending_clarification(self) -> dict | None:
        """The question asked in the turn right before this one and not answered yet: the next short sentence may be its answer."""
        c = self.clarifications[-1] if self.clarifications else None
        return c if c and c["status"] == "open" and c["turn"] == self.turn - 1 else None

    # ---- objects, contradictions, subtasks ------------------------------------------------------------------------------------------------------------------------------
    def note_objects(self, route: dict, id_args: dict) -> None:
        for arg, kind in id_args.items():
            if route.get(arg):
                self.objects.append({"kind": kind, "id": route[arg], "turn": self.turn})

    def talked_about(self, kind: str) -> set[str]:
        return {o["id"] for o in self.objects if o["kind"] == kind}

    def note_contradiction(self, field_name: str, values: list[str]) -> None:
        self.contradictions.append({"turn": self.turn, "field": field_name, "values": list(values)})

    def snapshot(self) -> dict:
        """The business state as plain data (tests and traces): drafts with their open fields, corrections, contradictions, objects talked about, the person refused."""
        return {"drafts": [{**d.args(), "status": d.status, "missing": d.missing()} for d in self.drafts], "open_info": [dict(i) for i in self.open_info], "corrections": [dict(c) for c in self.corrections],
                "contradictions": [dict(c) for c in self.contradictions], "objects": [dict(o) for o in self.objects], "subtasks": [dict(s) for s in self.subtasks], "clarifications": [dict(c) for c in self.clarifications], "focus_person": self.focus_person, "turn": self.turn}
