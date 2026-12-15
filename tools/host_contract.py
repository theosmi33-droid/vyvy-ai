#!/usr/bin/env python3
"""The interface contracts the host application has NOT given (P0-005), as a table that is also the release gate.

Nothing here is a statement of the host: each line is something the Vyvy engine RELIES ON, with the evidence there is for it today. `tests/test_host_contract.py` runs one test per line against a SIMULATED host
(proves the test can pass and can fail, nothing about the real host) and against a REAL authorised test instance when a fixture is given (`VYVY_HOST_FIXTURE=module:factory`). A line is `belegt` only with the
run of such a test against an authorised instance. While a line is not `belegt`, it is a release blocker. An API description does not replace the test: it says what the host sends, not what it withholds.

  python tools/host_contract.py status      # the blockers and the evidence
  python tools/host_contract.py gate        # exit 1 while any blocker is open (the freeze may call it)
"""

from __future__ import annotations

import json
import sys

AREAS = ("kalender", "e-mail", "ablage", "anmeldung", "wissenssuche", "objektrechte", "aktionen", "cache", "audit")

# id, area, what the engine relies on, evidence today (source reading 08.12.2026 is NOT an instance run), the contract question that is open
CONTRACTS = [
    ("HC-KAL-1", "kalender", "Termine anderer Personen erscheinen nie in meinem Fenster, auch nicht innerhalb des Mandanten und auch nicht für die Administratorrolle.", "Quelltext: nur eigene Kalender und Team-Kalender mit Mitgliedszeile", "Gilt das auch für Serien-Vorkommen und für verschobene Termine?"),
    ("HC-KAL-2", "kalender", "Ein Termin, der gelöscht oder verschoben wurde, fehlt beziehungsweise steht am neuen Tag bei der nächsten Abfrage (kein veralteter Zwischenspeicher des Hosts).", "UNBELEGT", "Gibt es einen Zwischenspeicher im Host, mit welcher Lebensdauer?"),
    ("HC-KAL-3", "kalender", "Das Fenster höchstens 400 Tage; Zeiten in UTC; ganztägig mit exklusivem Ende; Offsets außer UTC verhalten sich wie dokumentiert.", "Quelltext: UTC, exklusives Ende; Offsets UNBELEGT", "Verhalten bei Offsets außer UTC"),
    ("HC-MAIL-1", "e-mail", "Ein Faden eines fremden Postfachs ist „nicht gefunden“ (404), nie sein Inhalt, nie ein Unterschied in der Antwortform zu einem nicht vorhandenen Faden.", "Quelltext: fremdes Konto 404 mailbox_not_found", "Gilt das auch für Anhänge desselben Fadens?"),
    ("HC-MAIL-2", "e-mail", "Pfade des Servers (storage_path der Anhänge) werden vom Adapter nie weitergegeben, auch wenn der Host sie sendet.", "Adapter-Test vorhanden (Simulation)", "Wird das Feld künftig entfernt?"),
    ("HC-ABL-1", "ablage", "Eine Datei eines fremden Büros ist für den Adapter „unbekannt“, nicht „nicht erlaubt“; ein Benennen oder Verschieben ändert die Kennung und lässt eine alte Kennung ins Leere laufen.", "Quelltext: 503 mandate_root_missing; Kennung = base64url des Pfads", "Zwei Dokumentnamensräume (Dateisystem und Datenbank): Abbildung?"),
    ("HC-ABL-2", "ablage", "Größen- und Zeilengrenzen der Downloads sind bekannt (Tabelle 200 Zeilen, Datei über 40 MB abgelehnt).", "Quelltext: Tabelle belegt; Dateigröße UNBELEGT", "Größengrenzen der Downloads"),
    ("HC-ANM-1", "anmeldung", "Eine abgelaufene Sitzung ergibt 401 (oder 302 auf die Anmeldeseite beim Anhang), nie eine leere Liste; der Adapter folgt der Weiterleitung nicht und meldet „nicht verfügbar“.", "Quelltext + Adapter-Test (Simulation)", "Sitzungsverlängerung für einen Hintergrunddienst?"),
    ("HC-ANM-2", "anmeldung", "Der Arbeitsplatzdienst handelt nur mit der Sitzung der angemeldeten Person; es gibt keinen Dienstschlüssel, der mehr sieht.", "Quelltext: kein Bearer- oder API-Schlüssel für Benutzer gefunden", "Ist ein Dienstkonto vorgesehen? (dann Rechte des Dienstkontos)"),
    ("HC-RAG-1", "wissenssuche", "Treffer der Wissenssuche gehören nur zu Objekten, die die fragende Person lesen darf; Auszüge enthalten keinen Text aus anderen Mandanten; Treffer vor dem Rechtefilter werden nicht gezählt oder gekürzt.", "Quelltext: Suche mit Limit vor dem Rechtefilter (Kalender) – für die Wissenssuche UNBELEGT", "Filter vor oder nach dem Limit?"),
    ("HC-REC-1", "objektrechte", "Ein entzogenes Recht gilt bei der nächsten Anfrage ohne Neustart (Lesen, Schreiben); eine alte Sitzung behält es nicht.", "UNBELEGT", "Wie schnell wirkt ein Rechteentzug auf bestehende Sitzungen?"),
    ("HC-REC-2", "objektrechte", "Die Sichtbarkeit je Termin („privat“) verbirgt Einzelheiten, wo sie das verspricht.", "Quelltext: je Termin nicht ausgewertet (UNBELEGT)", "Wirkung von „privat“"),
    ("HC-AKT-1", "aktionen", "Eine Aufgabe mit demselben Idempotenzschlüssel wird genau einmal angelegt; eine zweite Anfrage liefert dieselbe Kennung; nach einer Zeitüberschreitung lässt sich der Ausgang abfragen.", "Quelltext: Schreiben nur bei Aufgaben mit Schlüssel", "Statusabfrage nach Zeitüberschreitung"),
    ("HC-CAC-1", "cache", "Nach einem Rechteentzug oder Löschen eines Objekts ist es im Katalog (Auswahl der Objekte) bei der nächsten Abfrage nicht mehr enthalten.", "UNBELEGT", "Lebensdauer von Katalog-Zwischenspeichern im Host"),
    ("HC-PRV-1", "objektrechte", "Jede gelieferte Zeile (Termin, Faden, Aufgabe, Zeiteintrag) nennt ihren Eigentümer (Benutzer) und den Mandanten, damit Vyvy die Trennung je Zeile prüfen kann; heute nennt der Host keinen, die Zeilen haben „Eigentümer unbekannt“ und stützen sich allein auf den Filter des Hosts.", "Quelltext und Adapter: Zeilen ohne Eigentümerfeld (assigned_user nur bei Aufgaben)", "Kann der Host das Eigentümerfeld in den Lese-Antworten ergänzen?"),
    ("HC-DOC-1", "ablage", "Der Text eines Dokuments kommt je Seite ungekürzt mit Quelle (Datei, Seite) und nur für Objekte, die die fragende Person lesen darf; ein fremdes Dokument ist „unbekannt“.", "Quelltext 14.12.2026: die Wissenssuche liefert Auszüge bis 300 Zeichen; ein Lesevertrag für Seitentext oder Tabellen unter /api/v1 fehlt (nur ältere Pfade)", "Welcher Pfad liefert Seitentext und Tabellen eines Dokuments mit Rechteprüfung?"),
    ("HC-DAT-1", "wissenssuche", "Eine ausgefallene oder verspätete Quelle der Wissenssuche steht in einer Liste (unavailable_sources) und wird nie als „nichts gefunden“ gemeldet.", "Quelltext 14.12.2026: unavailable_sources vorhanden (Frist je Quelle 3 s); im Chat noch nicht angebunden", "Bleibt die Liste Teil des Vertrags?"),
    ("HC-ZEIT-1", "kalender", "Der Host nennt „heute“ und die Zeitzone; relative Angaben („nächsten Montag“) werden am Host-Datum der Zone Europa/Berlin gerechnet, auf einem Host in UTC genauso.", "Quelltext 14.12.2026: zwei Zonen in Gebrauch (Systemzone und Europa/Berlin)", "Welche Zone gilt für naive Zeitangaben?"),
    ("HC-AUD-1", "audit", "Jede Aktion liefert einen Prüfschlüssel (Anfragekennung), unter dem sie im Host nachschlagbar ist; Vyvy speichert nur diesen Schlüssel, nie Inhalt.", "UNBELEGT", "Format und Abfrageweg des Prüfschlüssels"),
    ("HC-AKT-2", "aktionen", "Eine bestätigungspflichtige Aktion wird nur ausgeführt, wenn die Zentrale eine serverseitig gespeicherte, einmalig verwendbare Bestätigung kennt, die an Benutzer, Mandant, Funktion, Parameter, betroffene Objekte und Gültigkeitsdauer gebunden ist; eine vom Browser oder von Vyvy gemeldete Bestätigung zählt nie; die Berechtigung wird unmittelbar vor der Ausführung erneut geprüft.", "UNBELEGT; Zielzustand des Architekturentscheids der Zentrale vom 15.12.2026, Umsetzung dort", "Wie ist die Bestätigung gebunden, wie wird eine verbrauchte oder abgelaufene abgewiesen?"),
    ("HC-CTX-1", "objektrechte", "Der Seitenkontext (geöffnete Mail, Kunde, Projekt, Dokument) ist für Vyvy nur ein Hinweis: die Zentrale prüft bei jeder Anfrage, ob die Person das genannte Objekt sehen oder bearbeiten darf, und liefert sonst „unbekannt“.", "UNBELEGT; Zielzustand des Architekturentscheids vom 15.12.2026", "Wo prüft die Zentrale die Objekte des Seitenkontexts?"),
    ("HC-EVT-1", "aktionen", "Geschäftsereignisse (neue Mail, neues Dokument, Frist, überfällige Aufgabe) erfasst die Zentrale unabhängig von der KI und hält sie bei ausgeschaltetem Arbeitsplatz vor; die Zustellung ist idempotent (keine verlorenen und keine doppelt verarbeiteten Ereignisse), und kein Ereignis löst allein eine folgenreiche Schreibaktion aus.", "UNBELEGT; Zielzustand des Architekturentscheids vom 15.12.2026", "Wie lange werden Ereignisse vorgehalten, wie wird doppelte Zustellung erkannt?"),
]


def status(evidence: dict | None = None) -> list[dict]:
    ev = evidence or {}
    return [{"id": i, "area": a, "relied_on": s, "evidence_today": e, "open_question": q, "belegt": bool(ev.get(i)), "instance_run": ev.get(i)} for i, a, s, e, q in CONTRACTS]


def open_blockers(evidence: dict | None = None) -> list[str]:
    return [r["id"] for r in status(evidence) if not r["belegt"]]


def main(argv: list[str] | None = None) -> int:
    cmd = (argv or sys.argv[1:] or ["status"])[0]
    if cmd == "status":
        for r in status():
            print(f"{r['id']:9} {r['area']:13} {'belegt' if r['belegt'] else 'OFFEN '}  {r['evidence_today']}")
        print(f"\n{len(open_blockers())} von {len(CONTRACTS)} Zusagen offen: Freigabe-Blocker, bis ein Lauf gegen eine autorisierte Testinstanz sie belegt.")
        return 0
    if cmd == "gate":
        blockers = open_blockers()
        print(json.dumps({"open": blockers}, ensure_ascii=False))
        return 1 if blockers else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
