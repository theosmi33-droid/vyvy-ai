"""Der Praxistest mit Büroleuten und erfundenen Unterlagen: Zeiten, Abbrüche und Urteile auf diesem Rechner festhalten und auswerten.

Nur mit VYVY_PRAXISTEST=<Ordner>; ohne die Einstellung gibt es keine Datei, keinen Knopf und keine Schnittstelle, und Vyvy behält wie immer nichts.
Von selbst geschrieben werden nur Zahlen (Dauer, Wartezeit, Zahl der Dateien, Ausgang). Frage und Antwort kommen erst dazu, wenn eine Person die Antwort beurteilt; die Seite sagt das vorher. Namen und Sitzungen stehen nirgends:
beurteilt wird Vyvy, nicht die Person.

    python -m vyvy_core.praxistest <Ordner>      Auswertung als Text
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import threading
from pathlib import Path

from .betriebssystem import nur_ich

URTEILE = {"verschickt": "So verschickt", "geaendert": "Nach Änderung verschickt", "nicht": "Hätte ich so nicht verschickt"}
AUSGANG = {"fertig": "beantwortet", "abgebrochen": "von der Person abgebrochen", "verlassen": "Seite geschlossen", "fehler": "Fehlermeldung"}
MAX_TEXT = 20000
MAX_GRUND = 1000


class Protokoll:
    def __init__(self, ordner: Path) -> None:
        self.datei = Path(ordner) / "praxistest.jsonl"
        self.datei.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(self.datei, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600))  # nicht beschreibbar: der Dienst startet nicht, statt eine Woche lang nichts festzuhalten
        nur_ich(self.datei)  # unter Windows gilt die Angabe 0o600 nicht; dort zählt die Rechteliste
        self._lock = threading.Lock()

    def _schreibe(self, art: str, **felder) -> bool:
        zeile = json.dumps({"zeit": dt.datetime.now().isoformat(timespec="seconds"), "art": art, **felder}, ensure_ascii=False)
        try:
            with self._lock, self.datei.open("a", encoding="utf-8") as f:
                f.write(zeile + "\n")
        except OSError as e:
            print(f"Praxistest: nicht festgehalten ({type(e).__name__})", file=sys.stderr, flush=True)
            return False
        return True

    def auftrag(self, kennung: str, ausgang: str, sekunden: float, gewartet: float, dateien: int, doc: dict | None, code: int = 0) -> None:
        d = doc or {}
        self._schreibe("auftrag", auftrag=kennung, ausgang=ausgang, sekunden=round(sekunden, 1), gewartet=round(gewartet, 1), dateien=dateien, status=d.get("status"), weg="programm" if d.get("weg_regel") == "schnellweg" else "modell",
                       markiert="[nicht geprüft" in d.get("text", "") or "[steht nicht im Auftrag" in d.get("text", ""), **({"code": code} if code else {}))

    def urteil(self, doc: dict) -> tuple[int, dict]:
        texte = {k: doc.get(k, "") for k in ("auftrag", "frage", "auswahl", "antwort", "grund")}
        if doc.get("urteil") not in URTEILE or not all(isinstance(t, str) for t in texte.values()) or not texte["antwort"].strip():
            return 400, {"fehler": "Das Urteil ist unvollständig."}
        ok = self._schreibe("urteil", urteil=doc["urteil"], **{k: t[:64 if k == "auftrag" else MAX_GRUND if k == "grund" else MAX_TEXT] for k, t in texte.items()})
        return (200, {"gespeichert": True}) if ok else (507, {"fehler": "Das Urteil konnte nicht gespeichert werden. Bitte der Testleitung Bescheid geben."})


def lies(datei: Path) -> list[dict]:
    zeilen = []
    for z in datei.read_text(encoding="utf-8").splitlines():
        try:
            zeilen.append(json.loads(z))
        except ValueError:  # beim Ausschalten des Rechners halb geschrieben
            continue
    return zeilen


def _rang(werte: list[float], anteil: float) -> float:
    s = sorted(werte)
    return s[min(len(s) - 1, max(0, -(-len(s) * anteil // 1).__trunc__() - 1))]


def _s(x: float) -> str:
    return f"{x:.0f} s"


def bericht(zeilen: list[dict]) -> str:
    auftraege = [z for z in zeilen if z.get("art") == "auftrag"]
    urteile: dict[str, dict] = {}
    for i, z in enumerate(z for z in zeilen if z.get("art") == "urteil"):
        urteile[z.get("auftrag") or f"ohne-{i}"] = z  # wer sich umentscheidet, zählt einmal, mit dem letzten Urteil
    if not auftraege and not urteile:
        return "Noch nichts festgehalten."
    aus = ["# Praxistest", ""]
    if zeilen:
        aus += [f"{zeilen[0]['zeit'][:10]} bis {zeilen[-1]['zeit'][:10]}, {len(auftraege)} Aufträge, {len(urteile)} beurteilt.", ""]
    aus += ["## Ausgang", *(f"- {name}: {n}" for k, name in AUSGANG.items() if (n := sum(a["ausgang"] == k for a in auftraege))), ""]
    if (modell := [a for a in auftraege if a["ausgang"] == "fertig" and a["weg"] == "modell"]):
        aus += ["## Zeiten der Antworten mit Sprachmodell"]
        for name, teil in (("ohne Datei", [a for a in modell if not a["dateien"]]), ("mit Datei", [a for a in modell if a["dateien"]])):
            if teil:
                t = [a["sekunden"] for a in teil]
                aus.append(f"- {name}: {len(t)} Antworten, Hälfte in {_s(_rang(t, .5))}, neun von zehn in {_s(_rang(t, .9))}, längste {_s(max(t))}")
        if (w := [a["gewartet"] for a in modell if a["gewartet"] >= 1]):
            aus.append(f"- auf einen freien Platz gewartet: {len(w)}-mal, längstens {_s(max(w))}")
        aus.append(f"- mit markierter ungeprüfter Stelle: {sum(a['markiert'] for a in modell)} von {len(modell)}")
        aus.append("")
    if (ab := [a["sekunden"] for a in auftraege if a["ausgang"] in ("abgebrochen", "verlassen")]):
        aus += [f"Abgebrochen wurde nach {_s(min(ab))} bis {_s(max(ab))}.", ""]
    aus += ["## Urteile", *(f"- {name}: {sum(u['urteil'] == k for u in urteile.values())}" for k, name in URTEILE.items()), ""]
    for k in ("nicht", "geaendert", "verschickt"):  # auch die verschickten: ein Fehler, den niemand bemerkt hat, wiegt am schwersten
        for u in (u for u in urteile.values() if u["urteil"] == k):
            aus += [f"### {URTEILE[k]} ({u['zeit'].replace('T', ' ')})", *([f"Grund: {u['grund']}", ""] if u.get("grund") else []), "**Aufgabe**", "", u.get("frage", ""), *(["", "**Mitgeschickter Text**", "", u["auswahl"]] if u.get("auswahl") else []), "", "**Antwort**", "", u["antwort"], ""]
    return "\n".join(aus)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    datei = Path(argv[0]) / "praxistest.jsonl" if len(argv) == 1 else None
    if datei is None or not datei.is_file():
        print("Aufruf: python -m vyvy_core.praxistest <Ordner mit praxistest.jsonl>", file=sys.stderr)
        return 2
    print(bericht(lies(datei)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
