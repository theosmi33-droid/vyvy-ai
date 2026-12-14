"""Neutral status report of the engine for an application that does not presuppose any particular local AI: availability, capabilities, degradation and error picture in the application's own words.

The application asks "what can the assistant do right now?", never "which model runs?". No product, model or file name appears in the report; the load mode and the model class are internal and stay out of it.
`state` is the state of the supervisor (NORMAL, PROTECTION, CORE_ONLY, or None when no model server exists); `free_chat` is the experimental switch of the engine (off in the product).
"""

from __future__ import annotations


def report(state: str | None, free_chat: bool = False, reason: str = "") -> dict:
    """`available`: the language model answers. `degraded`: only the deterministic functions answer, and says so. `capabilities` names what works NOW (a language function is listed only when the model runs)."""
    model_ok = state == "NORMAL"
    caps = ["fachfunktionen", "dokumentfragen_mit_quelle", "rechnungsfelder"]
    if model_ok:
        caps += ["textbearbeitung", "formulieren", "zusammenfassen_aus_daten"]
        if free_chat:
            caps.append("freie_unterhaltung")
    degraded = state in (None, "CORE_ONLY", "PROTECTION")
    messages = {"PROTECTION": "Sprachfunktionen sind vorübergehend eingeschränkt (Schutz vor Ressourcenknappheit)", "CORE_ONLY": "Sprachfunktionen sind nicht verfügbar; Fachfunktionen laufen weiter"}
    why = "" if model_ok else messages.get(state or "", "Sprachfunktionen sind auf diesem Gerät nicht eingerichtet; Fachfunktionen laufen weiter")
    return {"available": model_ok, "degraded": degraded, "capabilities": caps, "message": why or reason, "error": ({"kind": "language_unavailable", "retry": state == "PROTECTION"} if not model_ok else None)}
