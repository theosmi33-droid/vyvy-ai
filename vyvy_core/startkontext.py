"""The prepared context of a session: what Vyvy may know from the first question on, without any learning phase.

Sources, each only as far as it is released:
  - the session of the host (GET /auth/session of the partner application, handed in by the host's code, never fetched or sent by Vyvy): the display name (for the form of address and the
    signature of a draft), the role and the enabled modules (which sources are connected). Identifiers, the tenant, the CSRF token and every other field are never taken over.
  - the organisation's setting: its legal space (DE, AT, CH), when it has one.
  - the getting-to-know at the first start (owner's order of 17.12.2026: at most four short questions, each optional): form of address and first name, region with an optional state or
    canton, the areas of use, the length of answers. It is kept for the session, and stored only with the consent to learn (Gedaechtnis, as confirmed preferences) – the memory is its
    only store, there is no second profile. What is already known (the host's name, confirmed entries) is not asked again.
  - the person's confirmed memory (only with that consent): preferences, and the legal space when a confirmed entry names exactly one country.
No conversation history, no document, no mail and no other personal data is taken over unasked. Nothing here is stored by this module.

The region is a default of the context, never the law that applies: a country the person names in a message wins (kern.Lauf.rechtsraum, suche.rechtsraum). The areas of use restrict
nothing and are not written into the model's instructions; they order the suggestions of the empty start screen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FREIGEGEBEN = ("display_name", "role", "modules_enabled")  # the fields of the host session Vyvy may read
LAENDER_NAME = {"DE": "Deutschland", "AT": "Österreich", "CH": "Schweiz"}
GEBIETE = {  # the states and cantons, for the optional choice after the country (holidays, terms and authorities differ by them)
    "DE": ("Baden-Württemberg", "Bayern", "Berlin", "Brandenburg", "Bremen", "Hamburg", "Hessen", "Mecklenburg-Vorpommern", "Niedersachsen", "Nordrhein-Westfalen", "Rheinland-Pfalz",
           "Saarland", "Sachsen", "Sachsen-Anhalt", "Schleswig-Holstein", "Thüringen"),
    "AT": ("Burgenland", "Kärnten", "Niederösterreich", "Oberösterreich", "Salzburg", "Steiermark", "Tirol", "Vorarlberg", "Wien"),
    "CH": ("Aargau", "Appenzell Ausserrhoden", "Appenzell Innerrhoden", "Basel-Landschaft", "Basel-Stadt", "Bern", "Freiburg", "Genf", "Glarus", "Graubünden", "Jura", "Luzern",
           "Neuenburg", "Nidwalden", "Obwalden", "Schaffhausen", "Schwyz", "Solothurn", "St. Gallen", "Tessin", "Thurgau", "Uri", "Waadt", "Wallis", "Zug", "Zürich"),
}
LAENGEN = {"kurz": "Antworte möglichst kurz.", "ausgewogen": "", "ausführlich": "Antworte ausführlich und erkläre die Schritte.", "automatisch": ""}  # balanced and automatic: no instruction
ANREDEN = {"du": "Duze die Person.", "sie": "Sieze die Person."}
BEREICHE = {"alltag": "Alltag und persönliche Organisation", "buero": "Büro und Verwaltung", "selbststaendig": "Selbstständigkeit und Unternehmen", "recherche": "Recherche und Wissen",
            "schreiben": "Schreiben und Kommunikation", "kreativ": "Kreativität und Ideen", "alles": "Einfach bei allem"}
_VORNAME = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' -]{0,39}")
_VORNAME_TEXT = "Vorname der Person: "
_REGION_TEXT = "Region der Person: "
_RECHTSRAUM_TEXT = "Rechtsraum: "


@dataclass(frozen=True)
class Startkontext:
    name: str = ""
    rolle: str = ""
    module: tuple[str, ...] = ()
    rechtsraum: str = ""  # DE, AT, CH or empty: then nothing is assumed (see suche.rechtsraum)
    gebiet: str = ""  # a state or canton of that country, or empty
    praeferenzen: tuple[str, ...] = field(default_factory=tuple)
    bereiche: tuple[str, ...] = ()  # keys of BEREICHE; never in the model's instructions

    def als_erinnerung(self) -> dict:
        """The context in the form the core reads (kern.erinnerungstext): only what changes an answer. The name is a key of its own: it is used only where a draft is written."""
        pref = list(self.praeferenzen)
        if self.gebiet and self.rechtsraum:
            pref.append(f"{_REGION_TEXT}{self.gebiet} ({LAENDER_NAME[self.rechtsraum]})")
        if self.rolle:
            pref.append(f"Rolle: {self.rolle}")
        return {"praeferenzen": pref, "fakten": [], "wege": [], "rechtsraum": self.rechtsraum, "name": self.name}


def bereinigt(angaben: dict | None) -> dict:
    """The answers of the getting-to-know, only the known keys and values: {"anrede", "vorname", "land", "gebiet", "bereiche", "laenge"}; everything else is dropped."""
    e = angaben or {}
    out: dict = {}
    if (a := str(e.get("anrede", "")).lower()) in ANREDEN:
        out["anrede"] = a
    if (v := str(e.get("vorname", "")).strip()) and _VORNAME.fullmatch(v):
        out["vorname"] = v
    if (land := str(e.get("land", "")).upper()) in LAENDER_NAME:
        out["land"] = land
        if (g := str(e.get("gebiet", "")).strip()) in GEBIETE[land]:
            out["gebiet"] = g
    if (b := [x for x in dict.fromkeys(e.get("bereiche") or []) if x in BEREICHE]):
        out["bereiche"] = ["alles"] if "alles" in b else b
    if (lg := str(e.get("laenge", "")).lower()) in LAENGEN:
        out["laenge"] = lg
    return out


def aus_host(sitzung: dict | None, organisation_rechtsraum: str = "", erste_angaben: dict | None = None, gedaechtnis_rechtsraum: str = "",
             gedaechtnis_praeferenzen: list[str] | None = None) -> Startkontext:
    """The session context from the released sources only. `sitzung` is the host's session object; every field outside FREIGEGEBEN is ignored. `erste_angaben` are the answers of the
    getting-to-know (see `bereinigt`); unknown values are ignored. The host's name wins over a first name given at the start."""
    s = {k: (sitzung or {}).get(k) for k in FREIGEGEBEN}
    e = bereinigt(erste_angaben)
    pref = [p for p in (ANREDEN.get(e.get("anrede", ""), ""), LAENGEN.get(e.get("laenge", ""), "")) if p] + list(gedaechtnis_praeferenzen or [])[:5]
    rr = e.get("land") or gedaechtnis_rechtsraum or organisation_rechtsraum or ""
    module = tuple(str(m)[:40] for m in (s.get("modules_enabled") or []) if isinstance(m, str))[:20]
    return Startkontext(name=str(s.get("display_name") or e.get("vorname") or "")[:80], rolle=str(s.get("role") or "")[:40], module=module, rechtsraum=rr if rr in LAENDER_NAME else "",
                        gebiet=e.get("gebiet", "") if e.get("land") else "", praeferenzen=tuple(dict.fromkeys(pref)), bereiche=tuple(e.get("bereiche", ())))


def bekannt(sitzung: dict | None) -> dict:
    """What the getting-to-know need not ask: the name the host releases (then no first name is asked)."""
    name = str(((sitzung or {}).get("display_name")) or "")[:80]
    return {"name": name} if name else {}


def als_eintraege(angaben: dict | None) -> list[str]:
    """The answers as the confirmed preferences the memory stores (one text each), and nothing else; `aus_eintraegen` reads them back."""
    e = bereinigt(angaben)
    out = [p for p in (ANREDEN.get(e.get("anrede", ""), ""), LAENGEN.get(e.get("laenge", ""), "")) if p]
    if e.get("vorname"):
        out.append(_VORNAME_TEXT + e["vorname"])
    if e.get("land"):
        out.append(_RECHTSRAUM_TEXT + LAENDER_NAME[e["land"]])
        if e.get("gebiet"):
            out.append(f"{_REGION_TEXT}{e['gebiet']} ({LAENDER_NAME[e['land']]})")
    if e.get("bereiche"):
        out.append("Schwerpunkte: " + ", ".join(BEREICHE[b] for b in e["bereiche"]))
    return out


def aus_eintraegen(texte: list[str]) -> dict:
    """The answers of the getting-to-know read back from the person's confirmed preferences (so that a stored answer is not asked again); entries of another kind are left out."""
    e: dict = {}
    namen = {v: k for k, v in LAENDER_NAME.items()}
    for t in texte:
        t = str(t).strip()
        if (k := next((k for k, v in ANREDEN.items() if v == t), "")):
            e["anrede"] = k
        elif (k := next((k for k, v in LAENGEN.items() if v and v == t), "")):
            e["laenge"] = k
        elif t.startswith(_VORNAME_TEXT):
            e["vorname"] = t[len(_VORNAME_TEXT):]
        elif t.startswith(_RECHTSRAUM_TEXT) and t[len(_RECHTSRAUM_TEXT):] in namen:
            e["land"] = namen[t[len(_RECHTSRAUM_TEXT):]]
        elif (m := re.fullmatch(re.escape(_REGION_TEXT) + r"(.+) \((Deutschland|Österreich|Schweiz)\)", t)):
            e["gebiet"] = m.group(1)
            e.setdefault("land", namen[m.group(2)])
        elif t.startswith("Schwerpunkte: "):
            e["bereiche"] = [k for k, v in BEREICHE.items() if v in t]
    return bereinigt(e)


def ist_eintrag(text: str) -> bool:
    """Whether a stored preference is an answer of the getting-to-know (it is replaced when the answers change)."""
    return bool(aus_eintraegen([text]))


def zusammenfuehren(start: dict | None, gedaechtnis: dict | None, anfrage: str = "") -> dict | None:
    """The session context and the memory of this request, one form; the memory's legal space only when the session gives none. Only what this request needs: the name is given only to a
    request to write a text (signature, greeting of a draft)."""
    if not start and not gedaechtnis:
        return None
    a, b = start or {}, gedaechtnis or {}
    gemerkt = [p for p in b.get("praeferenzen", []) if not ist_eintrag(p)]  # stored answers of the getting-to-know are read in their own form, never as raw lines
    if not a and (antworten := aus_eintraegen(b.get("praeferenzen", []))):
        a = aus_host(None, erste_angaben=antworten).als_erinnerung()
    out = {"praeferenzen": list(dict.fromkeys([*a.get("praeferenzen", []), *gemerkt]))[:8], "fakten": b.get("fakten", []), "wege": b.get("wege", []),
           "rechtsraum": a.get("rechtsraum") or b.get("rechtsraum", "")}
    if a.get("name") and _schreibauftrag(anfrage):
        out["praeferenzen"] = [*out["praeferenzen"], f"Name der Person (für Gruß und Unterschrift des Entwurfs): {a['name']}"]
    return out


def _schreibauftrag(anfrage: str) -> bool:
    from . import kern

    return bool(kern._SCHREIB_VERB.search(anfrage) and kern._SCHREIB_TEXT.search(anfrage))
