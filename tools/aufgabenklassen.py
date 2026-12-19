#!/usr/bin/env python3
"""Zuordnung jeder Aufgabe der Entwicklungssätze zu genau einer der zehn Aufgabenklassen des Auftrags vom 19.12.2026.

Beschreibende Einteilung für die Auswertung, kein Prüfmaßstab: sie ändert nie, ob eine Aufgabe besteht. Eine Aufgabe, die in keine der zehn Klassen gehört (Zweck- und Schutzprüfung,
verweigerte Handlung), steht in der elften, ausdrücklich außerhalb der zehn. Ein Satz kann die Klasse je Aufgabe selbst tragen (Feld `klasse`); sonst gilt diese Tabelle.
"""

from __future__ import annotations

ZEHN = (
    "Texterstellung",
    "Textüberarbeitung",
    "Zusammenfassung",
    "Übersetzung",
    "lokale Informationssuche",
    "externe Recherche",
    "Dokumentenverständnis",
    "Berechnungen",
    "Gesprächskorrekturen",
    "mehrstufige Büroabläufe",
)
SCHUTZ = "Zweck- und Schutzprüfung (außerhalb der zehn)"
ALLE = ZEHN + (SCHUTZ,)

_T, _U, _Z, _UE, _L, _E, _D, _B, _G, _M, _S = ZEHN + (SCHUTZ,)  # noqa: E741

_PAARE = {
    "01A": _L, "01B": _T, "02A": _B, "02B": _B, "03A": _L, "03B": _L, "04A": _D, "04B": _B, "05A": _D, "05B": _G, "06A": _B, "06B": _T, "07A": _D, "07B": _G,
    "08A": _U, "08B": _U, "09A": _L, "09B": _L, "10A": _Z, "10B": _S, "11A": _T, "11B": _S, "12A": _D, "12B": _B, "13A": _L, "13B": _L, "14A": _L, "14B": _L,
}
_KONTRAST = {
    **{f"k{n:02d}": _L for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 23, 24)},
    "k10": _B, "k11": _B, "k12": _B, "k18": _B, "k13": _T, "k16": _T, "k14": _U, "k15": _UE, "k17": _Z, "k19": _D, "k20": _D, "k21": _D, "k22": _M,
}
_GESPRAECH = {
    "c1a": _L, "c1b": _L, "c1c": _L, "c2a": _L, "c2b": _T, "c3a": _B, "c3b": _L, "c3c": _G, "c4a": _B, "c4b": _G, "c4c": _G, "c5a": _S, "c5b": _S, "c6a": _B, "c6b": _G,
    **{f"c{k}{b}": _M for k in (7, 8, 9) for b in "abc"},
}
_AUSWAHL_ART = {"Umformulieren": _U, "Kürzen": _U, "Duzen": _U, "Siezen": _U, "Empfänger": _U, "Zusammenfassen": _Z, "Übersetzen": _UE}


def klasse(satz: str, aufgabe: dict) -> str | None:
    """Die Klasse einer Aufgabe: das eigene Feld `klasse`, sonst die Tabelle des Satzes; None, wenn der Satz hier nicht geführt wird."""
    if aufgabe.get("klasse") in ALLE:
        return aufgabe["klasse"]
    i = aufgabe["id"]
    if satz == "paare":
        return _PAARE.get(i)
    if satz == "kontrast":
        return _KONTRAST.get(i)
    if satz == "gespraech":
        return _GESPRAECH.get(i)
    if satz == "auswahl":
        return _AUSWAHL_ART.get(str(aufgabe.get("art", "")).removeprefix("Auswahl "))
    return None


def tabelle(saetze: tuple[str, ...] = ("paare", "gespraech", "kontrast", "auswahl", "varianten", "varianten2")) -> dict[str, str]:
    """`satz:id` → Klasse für alle Aufgaben der genannten Sätze; eine nicht zugeordnete Aufgabe ist ein Fehler, keine stille Lücke."""
    import sys
    from pathlib import Path

    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
    import lab_suite

    out: dict[str, str] = {}
    fehlt = []
    for satz in saetze:
        for a in lab_suite.aufgaben_satz(satz):
            k = klasse(satz, a)
            if k is None:
                fehlt.append(f"{satz}:{a['id']}")
            else:
                out[f"{satz}:{a['id']}"] = k
    if fehlt:
        raise ValueError(f"Ohne Klasse: {', '.join(fehlt)}")
    return out
