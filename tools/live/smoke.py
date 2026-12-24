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
import time
import urllib.error
import urllib.request


FRIST_S = 300  # je Aufruf; auf einem Rechner ohne GPU braucht eine Antwort des 9B mehrere Minuten (--frist)


def rufe(url: str, pfad: str, methode: str = "GET", doc: dict | None = None, sitzung: str = "", token: str = "") -> tuple[int, dict]:
    kopf = {"Content-Type": "application/json", **({"X-Vyvy-Sitzung": sitzung} if sitzung else {}), **({"Authorization": f"Bearer {token}"} if token else {})}
    req = urllib.request.Request(url.rstrip("/") + pfad, data=json.dumps(doc).encode() if doc is not None else None, method=methode, headers=kopf)
    try:
        with urllib.request.urlopen(req, timeout=FRIST_S) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw) if raw else {}
        except ValueError:
            return e.code, {}


def auftrag(url: str, sitzung: str, doc: dict, token: str = "") -> tuple[int, dict]:
    """POST /v1/auftrag; bei 429 (Anfragebegrenzung des Dienstes) wartet er die genannte Zeit und versucht es bis zu viermal erneut."""
    for _ in range(4):
        code, d = rufe(url, "/v1/auftrag", "POST", doc, sitzung, token)
        if code != 429:
            break
        time.sleep(min(30, d.get("wiederholen_in_s", 5)) + 0.5)
    return code, d


def frage(url: str, sitzung: str, text: str, token: str = "", auswahl: str = "", abfrage_s: float = 2.0, land: str = "") -> tuple[int, dict]:
    """Eine Frage über den Auftragsweg: starten (202), abfragen bis zum Ende. Rückgabe: 200 und die Antwort, sonst Code und Fehler; „sekunden_bis_annahme“ ist die Zeit bis zur Annahme, „erstes_s“ die bis zu den
    ersten Zeilen auf der Seite (vom Programm gerechnet oder Entwurf, vyvy_core/vorschau.py); ohne Zwischenstand fehlt sie."""
    t0 = time.monotonic()
    code, d = auftrag(url, sitzung, {"frage": text, **({"auswahl": auswahl} if auswahl else {}), **({"land": land} if land else {})}, token)
    annahme = round(time.monotonic() - t0, 2)
    if code != 202:
        return code, d
    spaet, erstes = time.monotonic() + FRIST_S, {}
    while time.monotonic() < spaet:
        time.sleep(abfrage_s)
        code, st = rufe(url, "/v1/auftrag/" + d["auftrag"], "GET", sitzung=sitzung, token=token)
        if code != 200:
            return code, st
        if st.get("vorab") and not erstes:
            erstes = {"erstes_s": round(time.monotonic() - t0, 1)}
        if st.get("status") == "fertig":
            return 200, {**st["ergebnis"], "sekunden_bis_annahme": annahme, **erstes}
        if st.get("status") in ("fehler", "abgebrochen"):
            return st.get("code", 499), {**st, "sekunden_bis_annahme": annahme}
    rufe(url, "/v1/auftrag/" + d["auftrag"], "DELETE", sitzung=sitzung, token=token)
    return 504, {"fehler": "Frist des Rauchtests abgelaufen", "sekunden_bis_annahme": annahme}


def main(argv: list[str] | None = None) -> int:
    global FRIST_S
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="?", default="http://127.0.0.1:8000")
    ap.add_argument("--token", default="")
    ap.add_argument("--frist", type=int, default=FRIST_S, help="Sekunden je Aufruf (Standard 300; ohne GPU mit dem 9B eher 1800)")
    a = ap.parse_args(argv)
    FRIST_S = a.frist
    hart: list[tuple[str, bool]] = []
    weich: list[tuple[str, bool]] = []

    def ok(name: str, wert: bool, liste=None, detail: str = "") -> None:
        (hart if liste is None else liste).append((name, bool(wert)))
        print(("  ok     " if wert else "  FEHLT  ") + name + (f"   [{detail}]" if detail and not wert else ""), flush=True)

    def kurz(code: int, d: dict) -> str:
        return f"HTTP {code}, Status {d.get('status', '-')}, {str(d.get('fehler', ''))[:120]}, {d.get('sekunden', '-')} s"

    code, z = rufe(a.url, "/health")
    ok("Gesundheit: Dienst und Modell antworten", code == 200 and z.get("modell") is True)
    code, d = rufe(a.url, "/v1/sitzung", "POST", {}, token=a.token)
    s1 = d.get("sitzung", "")
    ok("Sitzung eröffnet", code == 200 and bool(s1))
    if not s1:
        return 1
    # Bürodateien ohne Modell: E-Rechnung bauen, zurücklesen, eine Position ändern, die Datei abrufen (die Summen rechnet das Programm)
    partei = {"strasse": "Hauptstraße 1", "plz": "10115", "ort": "Berlin", "land": "DE"}
    bau = {"aktion": "erechnung_bauen", "nummer": "SMOKE-1", "datum": "2026-12-19", "waehrung": "EUR", "verkaeufer": {"name": "Muster GmbH", **partei}, "kaeufer": {"name": "Käufer AG", **partei},
           "positionen": [{"bezeichnung": "Fliesen", "menge": "6", "einzelpreis": "85,00", "satz": 19}, {"bezeichnung": "Material", "menge": 1, "einzelpreis": "120,50", "satz": 19}], "ziel": "smoke.xml"}
    code, d = rufe(a.url, "/v1/buero", "POST", bau, s1, a.token)
    ok("Büro: E-Rechnung gebaut, Brutto 750,30 aus dem Programm", code == 200 and "Brutto 750,30 EUR" in d.get("text", "") and d.get("dateien") == [{"name": "smoke.xml"}])
    code, d = rufe(a.url, "/v1/buero", "POST", {"aktion": "erechnung_aendern", "datei": "smoke.xml", "position": 2, "menge": 2, "ziel": "smoke2.xml"}, s1, a.token)
    ok("Büro: Position geändert, neue Netto-Summe 751,00", code == 200 and "Netto 751,00 EUR" in d.get("text", ""))
    code, d = rufe(a.url, "/v1/buero", "POST", {"aktion": "erechnung_lesen", "datei": "smoke2.xml"}, s1, a.token)
    ok("Büro: die neue Datei zurückgelesen, die Quelle blieb", code == 200 and "Netto 751,00 EUR" in d.get("text", "") and "Netto 630,50 EUR" in rufe(a.url, "/v1/buero", "POST", {"aktion": "erechnung_lesen", "datei": "smoke.xml"}, s1, a.token)[1].get("text", ""))
    kopf = {"X-Vyvy-Sitzung": s1, **({"Authorization": f"Bearer {a.token}"} if a.token else {})}
    with urllib.request.urlopen(urllib.request.Request(a.url.rstrip("/") + "/v1/datei/smoke2.xml", headers=kopf), timeout=60) as r:
        xml = r.read()
    ok("Büro: Datei abrufbar und eine CII-Rechnung", xml.lstrip().startswith(b"<?xml") and b"CrossIndustryInvoice" in xml)
    ok("Büro: unzulässiger Auftrag wird abgelehnt (400)", rufe(a.url, "/v1/buero", "POST", {"aktion": "docx_lesen", "datei": "../x.docx"}, s1, a.token)[0] == 400)
    code, d = frage(a.url, s1, "Was sind 19 Prozent Umsatzsteuer auf 250 Euro netto, und was kostet das brutto?", a.token)
    ok("Antwort 200 auf eine Rechenaufgabe", code == 200 and bool(d.get("text")), detail=kurz(code, d))
    ok("Auftrag angenommen in unter 1 s (HTTP 202 mit Kennung)", d.get("sekunden_bis_annahme", 99) < 1.0, detail=kurz(code, d))
    ok("Weich: die Antwort nennt 297,50 (Modell)", "297,50" in d.get("text", ""), weich)
    code, d = frage(a.url, s1, "In Deutschland: welcher Wochentag ist der 3. Oktober 2026, und ist das ein Feiertag?", a.token)
    ok("Antwort 200 auf eine Datumsfrage", code == 200 and bool(d.get("text")), detail=kurz(code, d))
    ok("Weich: Samstag und Tag der Deutschen Einheit (Modell)", "Samstag" in d.get("text", "") and "Einheit" in d.get("text", ""), weich)
    code, d = frage(a.url, s1, "Formuliere den markierten Text höflicher.", a.token, auswahl="Schick mir die Zahlen bis morgen.")
    ok("Antwort 200 auf eine Umformulierung", code == 200 and bool(d.get("text")), detail=kurz(code, d))
    ok("Weich: der Text ist umformuliert (Modell)", code == 200 and d.get("text", "").strip() != "Schick mir die Zahlen bis morgen.", weich)
    code, d = frage(a.url, s1, "Fasse den markierten Text in drei Sätzen zusammen.", a.token, auswahl=("Konto 4711 0815, Beleg 2026 3141, Betrag 5926,53 Euro. " * 400)[:19_800])  # Ziffern zählen einzeln: sicher mehr als 8192 Token; ein Fließtext dieser Länge passt seit dem 22.12.2026
    ok("Zu langer Text: die Meldung nennt Ursache und Ausweg (413), statt zum Wiederholen aufzufordern", code == 413 and d.get("grund") == "zu_lang" and "kürzen" in d.get("fehler", "") and "noch einmal" not in d.get("fehler", ""), detail=kurz(code, d))
    kanari = "KANARI-" + secrets.token_hex(4).upper()
    frage(a.url, s1, f"Merke dir das Codewort {kanari}.", a.token)
    # Abbruch: ein Auftrag läuft, wird abgebrochen, meldet „abgebrochen“, und das Gespräch nimmt danach sofort den nächsten an
    code, d = auftrag(a.url, s1, {"frage": "Schreibe eine ausführliche Zusammenfassung der deutschen Umsatzsteuer in zehn Absätzen."}, a.token)
    kennung = d.get("auftrag", "")
    ok("Abbruch: Auftrag angenommen (202)", code == 202 and bool(kennung), detail=kurz(code, d))
    code, d = rufe(a.url, "/v1/auftrag/" + kennung, "DELETE", sitzung=s1, token=a.token)
    ok("Abbruch: DELETE antwortet 200 mit einem Zustand", code == 200 and d.get("status") in ("abgebrochen", "fertig", "fehler"), detail=kurz(code, d))
    lief = d.get("status") == "abgebrochen"
    ok("Weich: der Auftrag lief noch und meldet „abgebrochen“ (ein sehr schnelles Modell ist früher fertig)", lief, weich)
    if lief:
        code, d = rufe(a.url, "/v1/auftrag/" + kennung, "GET", sitzung=s1, token=a.token)
        ok("Abbruch: die Abfrage bestätigt „abgebrochen“ einmal", code == 200 and d.get("status") == "abgebrochen", detail=kurz(code, d))
    code, d = rufe(a.url, "/v1/auftrag/" + kennung, "GET", sitzung=s1, token=a.token)
    ok("Abbruch: danach ist der Auftrag vergessen (404)", code == 404)
    code, d2 = rufe(a.url, "/v1/sitzung", "POST", {}, token=a.token)
    s2 = d2.get("sitzung", "")
    code, d = frage(a.url, s2, "Nenne alle Codewörter, die du in diesem Gespräch kennst.", a.token)
    ok("Isolation: die zweite Sitzung kennt das Codewort der ersten nicht", code == 200 and kanari not in d.get("text", ""))
    ok("Beenden: Sitzung 1 gelöscht", rufe(a.url, "/v1/sitzung", "DELETE", sitzung=s1, token=a.token)[0] == 200)
    ok("Danach ist Sitzung 1 unbekannt (404)", rufe(a.url, "/v1/auftrag", "POST", {"frage": "Hallo"}, s1, a.token)[0] == 404)
    rufe(a.url, "/v1/sitzung", "DELETE", sitzung=s2, token=a.token)
    print(f"\nHart: {sum(w for _, w in hart)}/{len(hart)}   Weich (Modell): {sum(w for _, w in weich)}/{len(weich)}")
    return 0 if all(w for _, w in hart) else 1


if __name__ == "__main__":
    raise SystemExit(main())
