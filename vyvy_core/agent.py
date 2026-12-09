"""Agentic work on the partner application: a short plan of read steps and proposed actions, executed under confirmation.

The model plans: it names up to five steps, each either a read tool (executed at once, deterministic, authorised) or a catalogue action (never executed by the plan: it becomes a
proposal). The plan sees only the request and the list of objects the person may use, never the content of mails, documents or web pages, so nothing inside them can add a step.
Results of read steps do not feed back into the plan in this version; requests whose second step depends on the first answer are split by the person.

Confirmation: the person sees every proposed action with its exact data and confirms them one by one or together. Each confirmed action is compared with the proposal, authorised
again, run through the ledger (at most once, never repeated blindly after a timeout) and logged. The run stops at the first action that fails or has an unclear outcome, so later
actions never run on an uncertain basis.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field

from . import tools as T
from .actions import CATALOGUE, PartnerActions, ValidationError, validate
from .auth import ConfirmationSeal, Identity, Ledger, Policy, canonical
from .data import PartnerData
from .llm import Chat

MAX_STEPS = 5
MAX_ACTIONS = 3
PLAN_SCHEMA = {"type": "object", "properties": {"steps": {"type": "array", "maxItems": MAX_STEPS, "items": {"type": "object", "properties": {
    "kind": {"type": "string", "enum": ["read", "act"]}, "name": {"type": "string"}, "args": {"type": "object", "additionalProperties": {"type": ["string", "null"]}}},
    "required": ["kind", "name", "args"], "additionalProperties": False}}}, "required": ["steps"], "additionalProperties": False}
PLAN_PROMPT = """Du planst Büroarbeit in höchstens fünf Schritten. Jeder Schritt ist entweder "read" (Werkzeug lesen: {tools}) oder "act" (Aktion vorschlagen: {actions}).
Aktionen werden nur vorgeschlagen und erst nach Bestätigung der Person ausgeführt. Datumsangaben als JJJJ-MM-TT (heute ist {today}), Zeiten als HH:MM. Nutze nur Kennungen aus der Liste.
Erfinde keine Angaben, die die Person nicht genannt hat; fehlt eine Pflichtangabe, plane keinen Schritt dafür. Gib nur das JSON aus."""


@dataclass
class Proposal:
    action: str
    args: dict
    description: str
    risk: str
    key: str
    issued: str = ""  # time of issue and MAC of an expiring confirmation (auth.ConfirmationSeal); empty without a seal
    mac: str = ""


@dataclass
class AgentResult:
    status: str  # ok, nothing_to_do, refused_all
    reads: list[dict] = field(default_factory=list)
    proposals: list[Proposal] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    text: str = ""
    plan: list[dict] = field(default_factory=list)


class Agent:
    def __init__(self, chat: Chat, data: PartnerData, policy: Policy, partner: PartnerActions, ledger: Ledger | None = None, today=dt.date.today, seal: ConfirmationSeal | None = None) -> None:
        self.chat, self.data, self.policy, self.partner, self.ledger, self.today = chat, data, policy, partner, ledger or Ledger(), today
        self.seal = seal
        self.ledger.register_confirmer(seal)
        self.audit: list[dict] = []

    def run(self, who: Identity, utterance: str, catalog: dict) -> AgentResult:
        today = self.today()
        listing = "\n".join(f"{k}: " + "; ".join(f"{i} ({t})" for i, t in v.items()) for k, v in catalog.items() if v)
        out = self.chat.complete([{"role": "system", "content": PLAN_PROMPT.format(tools=", ".join(T.TOOLS), actions=", ".join(CATALOGUE), today=today.isoformat()) + "\nVerfügbar:\n" + listing},
                                  {"role": "user", "content": utterance}], schema=PLAN_SCHEMA, max_tokens=400)
        try:
            steps = json.loads(out.text).get("steps", [])
        except json.JSONDecodeError:
            return AgentResult("nothing_to_do", problems=["Der Plan war nicht lesbar."], text="Ich konnte daraus keinen Arbeitsplan machen.")
        res = AgentResult("ok", plan=steps[:MAX_STEPS])
        for st in steps[:MAX_STEPS]:
            name, args = st.get("name", ""), {k: v for k, v in (st.get("args") or {}).items() if v is not None}
            if st.get("kind") == "read":
                self._read(who, name, args, today, res)
            else:
                self._propose(who, name, args, res)
        if len(res.proposals) > MAX_ACTIONS:
            res.problems.append(f"Mehr als {MAX_ACTIONS} Aktionen in einer Anfrage: nur die ersten {MAX_ACTIONS} werden vorgeschlagen.")
            res.proposals = res.proposals[:MAX_ACTIONS]
        if not res.reads and not res.proposals:
            res.status = "refused_all" if res.problems else "nothing_to_do"
        res.text = self._text(res)
        return res

    def _read(self, who: Identity, name: str, args: dict, today: dt.date, res: AgentResult) -> None:
        if name not in T.TOOLS:
            res.problems.append(f"Unbekanntes Werkzeug „{name}“ abgelehnt.")
            return
        objects = {typ: args[a] for a, typ in T.OBJECT_ARGS.get(name, {}).items() if a in args}
        d = self.policy.authorize(who, T.READ_ACTIONS[name], args, objects)
        if not d.allowed:
            res.problems.append(f"{name}: {d.reason}")
            return
        r = T.TOOLS[name](who, self.data, today, **args)
        res.reads.append({"tool": name, "ok": r.ok, "text": r.text_de or (r.abstain or ""), "sources": r.sources, "needs_llm": r.needs_llm})

    def _propose(self, who: Identity, name: str, args: dict, res: AgentResult) -> None:
        try:
            clean = validate(name, args)
        except ValidationError as e:
            res.problems.append(f"Aktion abgelehnt: {e}")
            return
        spec = CATALOGUE[name]
        d = self.policy.authorize(who, spec.authorisation, clean)
        if not d.allowed:
            res.problems.append(f"{name}: {d.reason}")
            return
        res.proposals.append(Proposal(name, clean, spec.describe(clean), spec.risk, canonical(who, name, clean), **(self.seal.issue(who, name, clean) if self.seal else {})))

    def _text(self, res: AgentResult) -> str:
        parts = [r["text"] for r in res.reads if r["text"]]
        if res.proposals:
            lines = [f"{i}. {p.description}" + ("  [nicht rückgängig zu machen]" if p.risk == "irreversible" else "") for i, p in enumerate(res.proposals, 1)]
            parts.append("Vorgeschlagene Aktionen, noch nichts ausgeführt. Bitte genau diese Angaben bestätigen:\n" + "\n".join(lines))
        if res.problems:
            parts.append("Nicht umgesetzt:\n" + "\n".join(f"- {p}" for p in res.problems))
        return "\n\n".join(parts) or "Dazu ist nichts zu tun."

    def confirm(self, who: Identity, proposals: list[Proposal], confirmed: list[dict], acknowledge_irreversible: set[str] | None = None) -> list[dict]:
        """confirmed[i] are the arguments the person confirmed for proposals[i]. Stops at the first failure or unclear outcome."""
        outcomes: list[dict] = []
        for p, c in zip(proposals, confirmed):
            if c != p.args:
                outcomes.append({"action": p.action, "status": "refused", "message": "Die bestätigten Angaben weichen vom Vorschlag ab."})
                break
            if p.risk == "irreversible" and p.key not in (acknowledge_irreversible or set()):
                outcomes.append({"action": p.action, "status": "refused", "message": "Nicht rückgängig zu machende Aktion: ausdrückliche zusätzliche Bestätigung fehlt."})
                break
            if self.seal is not None and (why := self.seal.check(who, p.action, p.args, p.issued, p.mac)):
                outcomes.append({"action": p.action, "status": "refused", "message": why})
                break
            d = self.policy.authorize(who, CATALOGUE[p.action].authorisation, p.args)  # again, right before the effect
            if not d.allowed:
                outcomes.append({"action": p.action, "status": "refused", "message": d.reason})
                break
            out = self.ledger.execute_once(p.key, lambda p=p: self.partner.perform(who, p.action, p.args), lambda p=p: self.partner.status(who, p.action, p.args))
            outcomes.append({"action": p.action, **out})
            self.audit.append({"user": who.user, "tenant": who.tenant, "action": p.action, "args": p.args, "outcome": out.get("status")})
            if out.get("status") not in ("done",):
                break
        return outcomes
