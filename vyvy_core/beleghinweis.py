"""Der Beweisprüfer (beweis.py) als reiner Hinweisgeber, Entscheidung des Eigentümers vom 24.12.2026. Er läuft im Hintergrund, sobald ein oder zwei Belege im Gespräch liegen und niemand auf eine Antwort wartet.

Er urteilt nie: Aus „passt nicht“ wird „Fällt auf … Bitte am Beleg nachsehen“. „Stimmt“ sagt Vyvy nur, wenn auch er alles nachrechnen konnte (blind gemessen: 13 fälschlich bestätigte Fehler ohne ihn, 3 mit ihm, Lauf 51474232917)."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

from . import beweis
from . import bueroweg as BW
from . import gespraechsdateien as GD
from . import nachrechnung as NR

#: eine Aussage, keine Anweisung: Liefert das Modell keinen Text, steht diese Zeile so vor der Person
OFFEN = "Vom Programm geprüft: Nicht alle Rechnungen dieser Belege ließen sich nachrechnen. Eine vollständige Prüfung war nicht möglich."
_BESTAETIGT = ("beleg", "tabelle", "mengen", "preise")


def belege(ordner: Path, namen: list[str]) -> list[tuple[str, str]]:
    """Die Belege des Gesprächs in der Form zum Nachrechnen; leer bei mehr als zweien (dann ist nicht klar, welcher gegen welchen gilt) und bei Dateien ohne Rechnungen."""
    lesbar = [x for n in namen for x in GD.vorab("", [n])]
    if not 1 <= len(lesbar) <= 2:
        return []
    aus = []
    for _, x in lesbar:
        text = BW.werkzeug_aufruf(ordner, x["auftrag"])
        aus.append((GD.gelesene_datei(x["auftrag"]) or "", BW.nachrechenform(ordner, GD.gelesene_datei(x["auftrag"]) or "", text)))
    zahlen = beweis.nummeriere(aus).zahlen
    return aus if sum(len(z) >= 2 for z in zahlen.values()) >= 1 and sum(map(bool, zahlen.values())) >= 3 else []


def rechne(modell, bel: list[tuple[str, str]]) -> beweis.Ergebnis:
    """`modell(nachrichten, grammatik)` liefert den Text der Formeln; gerechnet wird hier."""
    blatt = beweis.nummeriere(bel)
    roh = modell(beweis.nachrichten(blatt), beweis.GRAMMATIK)
    try:
        regeln = [r for r in json.loads(roh)["regeln"] if isinstance(r, str)]
    except (ValueError, KeyError, TypeError):
        regeln = re.findall(r'"([A-Z]\d{1,3}(?:\.\.[A-Z]\d{1,3})? = [^"]+)"', roh or "")
    return beweis.pruefe(blatt, regeln)


def hinweise(e: beweis.Ergebnis) -> list[NR.Befund]:
    """Was dem Prüfer auffällt, immer als Hinweis und nie als Urteil."""
    return [b if b.stimmt else replace(b, stimmt=True, auffaellig=True, text=b.text.replace("Nachgerechnet in", "Fällt auf in").replace(", passt nicht:", ":") + " Bitte am Beleg nachsehen.") for b in e.befunde if not b.stimmt or b.auffaellig]


def verbinde(befunde: list[NR.Befund], e: beweis.Ergebnis | None, ganz: bool = True) -> tuple[list[NR.Befund], str]:
    """Die Befunde der Schnellspur mit dem Hinweis dieses Prüfers, dazu eine Zeile, wenn nicht alles zu prüfen war. Hat die Schnellspur schon etwas gefunden oder lief er noch nicht, bleibt alles, wie es ist.
    `ganz`: Es sind alle Belege gelesen, die er zusammen geprüft hat; nach dem ersten von zweien entfällt nur die voreilige Bestätigung."""
    if e is None or any(not b.stimmt or b.auffaellig for b in befunde):
        return befunde, ""
    neu = hinweise(e)
    if not neu and e.status == "SICHER":
        return befunde, ""
    bleibt = [b for b in befunde if b.thema not in _BESTAETIGT]
    if not ganz:
        return bleibt, ""
    return [*bleibt, *neu], "" if neu else OFFEN
