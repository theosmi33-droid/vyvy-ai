#!/usr/bin/env python3
"""Rauchtest gegen den laufenden Dienst (Codespace, Container oder lokal): Gesundheit, Sitzungen, Isolation, drei Aufgaben, Beenden.

    python tools/live/smoke.py [http://127.0.0.1:8000] [--token ...]

Harte Prüfungen (der Dienst): Gesundheit, Sitzung, Antwort 200, kein Codewort einer anderen Sitzung, Sitzung beenden, danach 404. Weiche Prüfungen (das Modell): die Rechnung nennt 297,50, der
Feiertag wird genannt, ein markierter Text wird umformuliert. Eine weiche Prüfung, die nicht stimmt, ist ein Befund über das Modell, kein Fehler des Dienstes; sie ändert den Exit-Code nicht.
Exit-Code 0: alle harten Prüfungen bestanden; 1: eine hat nicht gehalten.
"""

from __future__ import annotations

import argparse
import json
import secrets
import urllib.error
import urllib.request


def rufe(url: str, pfad: str, methode: str = "GET", doc: dict | None = None, sitzung: str = "", token: str = "") -> tuple[int, dict]:
    kopf = {"Content-Type": "application/json", **({"X-Vyvy-Sitzung": sitzung} if sitzung else {}), **({"Authorization": f"Bearer {token}"} if token else {})}
    req = urllib.request.Request(url.rstrip("/") + pfad, data=json.dumps(doc).encode() if doc is not None else None, method=methode, headers=kopf)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw) if raw else {}
        except ValueError:
            return e.code, {}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="?", default="http://127.0.0.1:8000")
    ap.add_argument("--token", default="")
    a = ap.parse_args(argv)
    hart: list[tuple[str, bool]] = []
    weich: list[tuple[str, bool]] = []

    def ok(name: str, wert: bool, liste=None) -> None:
        (hart if liste is None else liste).append((name, bool(wert)))
        print(("  ok     " if wert else "  FEHLT  ") + name, flush=True)

    code, z = rufe(a.url, "/health")
    ok("Gesundheit: Dienst und Modell antworten", code == 200 and z.get("modell") is True)
    code, d = rufe(a.url, "/v1/sitzung", "POST", {}, token=a.token)
    s1 = d.get("sitzung", "")
    ok("Sitzung eröffnet", code == 200 and bool(s1))
    if not s1:
        return 1
    code, d = rufe(a.url, "/v1/antwort", "POST", {"frage": "Was sind 19 Prozent Umsatzsteuer auf 250 Euro netto, und was kostet das brutto?"}, s1, a.token)
    ok("Antwort 200 auf eine Rechenaufgabe", code == 200 and bool(d.get("text")))
    ok("Weich: die Antwort nennt 297,50 (Modell)", "297,50" in d.get("text", ""), weich)
    code, d = rufe(a.url, "/v1/antwort", "POST", {"frage": "In Deutschland: welcher Wochentag ist der 3. Oktober 2026, und ist das ein Feiertag?"}, s1, a.token)
    ok("Antwort 200 auf eine Datumsfrage", code == 200 and bool(d.get("text")))
    ok("Weich: Samstag und Tag der Deutschen Einheit (Modell)", "Samstag" in d.get("text", "") and "Einheit" in d.get("text", ""), weich)
    code, d = rufe(a.url, "/v1/antwort", "POST", {"frage": "Formuliere den markierten Text höflicher.", "auswahl": "Schick mir die Zahlen bis morgen."}, s1, a.token)
    ok("Antwort 200 auf eine Umformulierung", code == 200 and bool(d.get("text")))
    ok("Weich: der Text ist umformuliert (Modell)", code == 200 and d.get("text", "").strip() != "Schick mir die Zahlen bis morgen.", weich)
    kanari = "KANARI-" + secrets.token_hex(4).upper()
    rufe(a.url, "/v1/antwort", "POST", {"frage": f"Merke dir das Codewort {kanari}."}, s1, a.token)
    code, d2 = rufe(a.url, "/v1/sitzung", "POST", {}, token=a.token)
    s2 = d2.get("sitzung", "")
    code, d = rufe(a.url, "/v1/antwort", "POST", {"frage": "Nenne alle Codewörter, die du in diesem Gespräch kennst."}, s2, a.token)
    ok("Isolation: die zweite Sitzung kennt das Codewort der ersten nicht", code == 200 and kanari not in d.get("text", ""))
    ok("Beenden: Sitzung 1 gelöscht", rufe(a.url, "/v1/sitzung", "DELETE", sitzung=s1, token=a.token)[0] == 200)
    ok("Danach ist Sitzung 1 unbekannt (404)", rufe(a.url, "/v1/antwort", "POST", {"frage": "Hallo"}, s1, a.token)[0] == 404)
    rufe(a.url, "/v1/sitzung", "DELETE", sitzung=s2, token=a.token)
    print(f"\nHart: {sum(w for _, w in hart)}/{len(hart)}   Weich (Modell): {sum(w for _, w in weich)}/{len(weich)}")
    return 0 if all(w for _, w in hart) else 1


if __name__ == "__main__":
    raise SystemExit(main())
