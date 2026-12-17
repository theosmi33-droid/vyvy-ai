"""The prepared context of a session: what Vyvy may know from the first question on, without any learning phase.

Sources, each only as far as it is released:
  - the session of the host (GET /auth/session of the partner application, handed in by the host's code, never fetched or sent by Vyvy): the display name (for the form of address and the
    signature of a draft), the role and the enabled modules (which sources are connected). Identifiers, the tenant, the CSRF token and every other field are never taken over.
  - the organisation's setting: its legal space (DE, AT, CH), when it has one.
  - the short personalisation at the first start, when the person gives it (form of address, country, length of answers); it may be skipped. It is kept for the session, and stored only
    with the consent to learn (Gedaechtnis, as confirmed preferences).
  - the person's confirmed memory (only with that consent): preferences, and the legal space when a confirmed entry names exactly one country.
No conversation history, no document, no mail and no other personal data is taken over unasked. Nothing here is stored by this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field

FREIGEGEBEN = ("display_name", "role", "modules_enabled")  # the fields of the host session Vyvy may read
LAENDER_NAME = {"DE": "Deutschland", "AT": "Österreich", "CH": "Schweiz"}
LAENGEN = {"kurz": "Antworte möglichst kurz.", "ausführlich": "Antworte ausführlich und erkläre die Schritte."}
ANREDEN = {"du": "Duze die Person.", "sie": "Sieze die Person."}


@dataclass(frozen=True)
class Startkontext:
    name: str = ""
    rolle: str = ""
    module: tuple[str, ...] = ()
    rechtsraum: str = ""  # DE, AT, CH or empty: then nothing is assumed (see suche.rechtsraum)
    praeferenzen: tuple[str, ...] = field(default_factory=tuple)

    def als_erinnerung(self) -> dict:
        """The context in the form the core reads (kern.erinnerungstext): only what changes an answer."""
        pref = list(self.praeferenzen)
        if self.name:
            pref.append(f"Name der Person (für Anrede und Unterschrift eines Entwurfs): {self.name}")
        if self.rolle:
            pref.append(f"Rolle: {self.rolle}")
        return {"praeferenzen": pref, "fakten": [], "wege": [], "rechtsraum": self.rechtsraum}


def aus_host(sitzung: dict | None, organisation_rechtsraum: str = "", erste_angaben: dict | None = None, gedaechtnis_rechtsraum: str = "",
             gedaechtnis_praeferenzen: list[str] | None = None) -> Startkontext:
    """The session context from the released sources only. `sitzung` is the host's session object; every field outside FREIGEGEBEN is ignored. `erste_angaben` is the optional first-start
    personalisation {"anrede": "du"|"sie", "land": "DE"|"AT"|"CH", "laenge": "kurz"|"ausführlich"}; unknown values are ignored."""
    s = {k: (sitzung or {}).get(k) for k in FREIGEGEBEN}
    e = erste_angaben or {}
    pref = [p for p in (ANREDEN.get(str(e.get("anrede", "")).lower(), ""), LAENGEN.get(str(e.get("laenge", "")).lower(), "")) if p] + list(gedaechtnis_praeferenzen or [])[:5]
    land = str(e.get("land", "")).upper()
    rr = land if land in ("DE", "AT", "CH") else (gedaechtnis_rechtsraum or organisation_rechtsraum or "")
    module = tuple(str(m)[:40] for m in (s.get("modules_enabled") or []) if isinstance(m, str))[:20]
    return Startkontext(name=str(s.get("display_name") or "")[:80], rolle=str(s.get("role") or "")[:40], module=module, rechtsraum=rr if rr in ("DE", "AT", "CH") else "",
                        praeferenzen=tuple(dict.fromkeys(pref)))


def zusammenfuehren(start: dict | None, gedaechtnis: dict | None) -> dict | None:
    """The session context and the memory of this request, one form; the memory's legal space only when the session gives none."""
    if not start and not gedaechtnis:
        return None
    a, b = start or {}, gedaechtnis or {}
    return {"praeferenzen": list(dict.fromkeys([*a.get("praeferenzen", []), *b.get("praeferenzen", [])]))[:8], "fakten": b.get("fakten", []), "wege": b.get("wege", []),
            "rechtsraum": a.get("rechtsraum") or b.get("rechtsraum", "")}
