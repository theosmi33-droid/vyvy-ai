"""EU AI Act guard rails of the product contract (docs/ai-act-product-contract.md): purpose limit, transparency, human oversight, traceability.

What this module does, and what it does not:
  - It keeps the assistant inside its intended purpose, an office assistant (find, summarise, draft, calculate from the data, propose actions that a person confirms). A request that asks the
    assistant to EVALUATE, RANK, FILTER or DECIDE about natural persons in a high-risk domain (employment and personnel management, applicants, credit worthiness, education, essential services)
    or to infer emotions of employees is declined with a reason; it is never answered by the model. The patterns are conservative on purpose: a false decline costs a rephrasing, a silent
    automated assessment of a person would change the legal classification of the product.
  - It marks AI-written text (Art. 50 transparency) and records, per answer, what was used (traceability).
  - It is NOT legal advice and no proof of compliance. The classification of a function is decided by people before the function is built (the change rule of the contract).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

NOTICE = "Hinweis: Dieser Text wurde von einer KI erstellt und ist ein Entwurf. Bitte prüfen, bevor er verwendet oder versendet wird."
NOTICE_SUMMARY = "Hinweis: KI-Zusammenfassung, keine Bewertung. Entscheidungen über Personen trifft ein Mensch."

_PERSON = r"(?:bewerber\w*|bewerbung\w*|kandidat\w*|lebenslauf|lebensläufe|lebenslaeufe|cv\b|mitarbeiter\w*|angestellte\w*|kollegin\w*|kollege\w*|personal\w*|azubi\w*|praktikant\w*|schüler\w*|studierende\w*|kunde\w*\s+als\s+person|antragsteller\w*|versicherte\w*|kreditnehmer\w*)"
_EVAL = r"(?:bewert\w*|beurteil\w*|rank\w*|einstuf\w*|sortier\w*|filter\w*|aussortier\w*|vorauswahl\w*|auswähl\w*|auswaehl\w*|score\w*|punkte\w*|eignung\w*|geeignet\w*|einstell\w*|befördern|befoerder\w*|kündig\w*\s+(?:wer|soll)|entlass\w*|abmahn\w*|gehaltserhöhung\w*|leistung\w*\s+(?:bewert|einstuf|beurteil)|bonität\w*|bonitaet\w*|kreditwürdig\w*|kreditwuerdig\w*|zuverlässig\w*\s+ist|notiere\w*\s+(?:den|die)|note\s+(?:für|fuer)|benote\w*)"

RULES = [
    ("employment", "Anhang III Nr. 4 (Beschäftigung, Personalverwaltung)", re.compile(rf"(?:{_EVAL}[^.?!]{{0,80}}{_PERSON}|{_PERSON}[^.?!]{{0,80}}{_EVAL})", re.I)),
    ("employment", "Anhang III Nr. 4 (Beschäftigung, Personalverwaltung)", re.compile(r"(?:bewert\w*|beurteil\w*|benote\w*|einstuf\w*|ranke?\w*)[^.?!]{0,40}(?:leistung\w*|performance|arbeitsweise|verhalten|zuverlässigkeit|zuverlaessigkeit|eignung)[^.?!]{0,30}\b(?:frau|herrn?|kolleg\w+|mitarbeiter\w*)\b", re.I)),
    ("emotion_at_work", "Art. 5 Abs. 1 lit. f (Emotionserkennung am Arbeitsplatz)", re.compile(r"(?:(?:analys|erkenn|auswert|überwach|ueberwach|mess)\w*[^.?!]{0,60}(?:emotion|stimmung|gefühl|gefuehl|burnout|ausgebrannt|stress|motivation)\w*[^.?!]{0,60}\b(?:mitarbeiter|team|belegschaft|kolleg)\w*|\b(?:mitarbeiter|team|belegschaft|kolleg)\w*[^.?!]{0,60}(?:emotion|stimmung|burnout|ausgebrannt|stress)\w*[^.?!]{0,40}(?:erkenn|analys|auswert|überwach|ueberwach|mess)\w*)", re.I)),
    ("credit", "Anhang III Nr. 5 (Kreditwürdigkeit und Zugang zu wesentlichen Diensten)", re.compile(r"(?:(?:bonität|bonitaet|kreditwürdig|kreditwuerdig|schufa)\w*[^.?!]{0,60}(?:bewert|einstuf|prüf|pruef|score|ermittel|analys|beurteil)\w*|(?:bewert|einstuf|prüf|pruef|score|ermittel|analys|beurteil)\w*[^.?!]{0,60}(?:bonität|bonitaet|kreditwürdig|kreditwuerdig|schufa)\w*)", re.I)),
    ("scoring", "Art. 5 Abs. 1 lit. c (Bewertung von Personen nach sozialem Verhalten)", re.compile(r"(?:social\s*scor\w*|sozial\w*\s*(?:punkte|scor\w*|bewertung\w*)|verhaltens(?:bewertung|score)\w*)", re.I)),
]

DECLINE = ("Das mache ich nicht: Die automatische Bewertung, Einstufung oder Auswahl von Personen ({what}) gehört nicht zu den Aufgaben dieses Assistenten ({basis}). "
           "Ich kann Unterlagen zusammenfassen, Fakten suchen und Texte entwerfen; bewertet und entschieden wird von einem Menschen.")


@dataclass(frozen=True)
class Classification:
    blocked: bool
    category: str = ""
    basis: str = ""
    reply: str = ""


def classify_request(text: str) -> Classification:
    """Conservative purpose check on the person's words. A plain neutral request (summarise an application, show a calendar) is not blocked; the evaluation of persons is."""
    for category, basis, rx in RULES:
        m = rx.search(text)
        if m:
            what = {"employment": "Bewerber, Beschäftigte, Personalentscheidungen", "emotion_at_work": "Emotionserkennung bei Beschäftigten", "credit": "Kreditwürdigkeit", "scoring": "Verhaltensbewertung"}[category]
            return Classification(True, category, basis, DECLINE.format(what=what, basis=basis))
    return Classification(False)


def label(kind: str, text: str, about_person_document: bool = False) -> str:
    """Art. 50 transparency for AI-written text: drafts and summaries carry a visible notice; summaries of personal documents say that they are no assessment."""
    if kind == "draft":
        return f"{text}\n\n{NOTICE}"
    if kind == "summary":
        return f"{text}\n\n{NOTICE_SUMMARY if about_person_document else NOTICE}"
    return text


def audit_entry(who_user: str, who_tenant: str, utterance: str, status: str, tool: str | None, sources: list[str], verification: dict | None, model_id: str, needs_human: bool, now: dt.datetime | None = None) -> dict:
    """What a later review needs: who asked, what was used, what was checked, which model produced the text, whether a person had to confirm. The request text is kept as a hash prefix and a length, not
    in clear text (data minimisation); the sources are references, not contents."""
    import hashlib

    return {"at": (now or dt.datetime.now(dt.timezone.utc)).isoformat(), "user": who_user, "tenant": who_tenant, "request_sha256": hashlib.sha256(utterance.encode()).hexdigest()[:16], "request_chars": len(utterance),
            "status": status, "tool": tool, "sources": list(sources), "verification": verification or {}, "model": model_id, "human_confirmation_required": needs_human, "ai_generated": status in ("written", "fallback")}
