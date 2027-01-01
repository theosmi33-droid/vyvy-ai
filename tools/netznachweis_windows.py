"""Netznachweis am gebauten Windows-Paket: Während des Betriebs geht keine Verbindung und keine Namensabfrage nach außen.

    paket\\python\\python.exe -B -X utf8 tools\\netznachweis_windows.py --paket paket --modelle <Datenordner>\\modell --aus netznachweis

Braucht Windows und Administratorrechte. Gezählt wird nicht stichprobenartig: Windows selbst protokolliert jede Verbindung (Sicherheitsprotokoll, Ereignisse 5154/5156/5157), jeden neuen Prozess (4688)
und jede Namensabfrage (DNS-Client, 3006). Die Einstellungen dafür werden vorher gesichert und hinterher zurückgestellt.

Ablauf: 1. Gegenprobe – das Python des Pakets versucht absichtlich eine Verbindung zu reservierten Testadressen (192.0.2.0/24, .invalid). Fehlt sie im Protokoll, ist der Nachweis ungültig.
2. Betrieb – Start ohne Rückfrage zum Herunterladen (die Modelle liegen schon da), Seite laden, Dateien hochladen (darunter ein Scan), Stellen suchen, frei fragen, Vorschlag, Ordner verknüpfen, einlesen, fragen, Leerlauf.
Gezählt werden alle Prozesse, die aus dem Start hervorgehen, und alle Programme im Paketordner. Nicht erfasst: der Browser und Windows selbst.
Das Ergebnis gilt für die ausgeführten Funktionen, dieses Paket und diesen Rechner. Es ist keine Freigabe."""
from __future__ import annotations

import argparse
import ctypes
import ipaddress
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"
VERBINDUNGEN = "{0CCE9226-69AE-11D9-BED3-505054503030}"  # Filterplattform-Verbindung (unabhängig von der Anzeigesprache)
PROZESSE = "{0CCE922B-69AE-11D9-BED3-505054503030}"  # Prozesserstellung
DNS_PROTOKOLL = "Microsoft-Windows-DNS-Client/Operational"
PROBE_TCP, PROBE_UDP, PROBE_NAME = "192.0.2.1", "192.0.2.2", "vyvy-netzprobe.invalid"
GEGENPROBE = f"""import os, socket
s = socket.socket(); s.settimeout(3); s.connect_ex(("{PROBE_TCP}", 9)); s.close()
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.sendto(b"probe", ("{PROBE_UDP}", 9)); u.close()
try:
    socket.getaddrinfo("{PROBE_NAME}", 443)
except OSError:
    pass
print(os.getpid())
"""


class Ungueltig(Exception):
    pass


# ---------------------------------------------------------------- Auswertung (ohne Windows prüfbar)
def ereignisse(xml: str) -> list[dict]:
    """Die Ausgabe von `wevtutil qe … /f:xml` als [{"id", "pid", "daten": {kleingeschriebener Feldname: Wert}}]."""
    xml = xml.lstrip("﻿").strip()
    if not xml:
        return []
    aus = []
    for e in ET.fromstring(f"<r>{xml}</r>"):
        system = e.find(f"{NS}System")
        ausfuehrung = system.find(f"{NS}Execution")
        daten = {d.get("Name", "").lower(): (d.text or "") for d in e.iter(f"{NS}Data")}
        aus.append({"id": int(system.find(f"{NS}EventID").text), "pid": int(ausfuehrung.get("ProcessID", "0")) if ausfuehrung is not None else 0, "daten": daten})
    return aus


def nachkommen(neue_prozesse: list[dict], wurzel: int) -> tuple[set[int], set[str]]:
    """Alle Prozesskennungen, die aus `wurzel` hervorgehen, und die Programmnamen dazu (Ereignis 4688, in zeitlicher Reihenfolge)."""
    drin, namen = {wurzel}, set()
    for e in neue_prozesse:
        d = e["daten"]
        neu, von = int(d.get("newprocessid", "0"), 16), int(d.get("processid", "0"), 16)
        if neu == wurzel or von in drin:
            drin.add(neu)
            namen.add(d.get("newprocessname", "").rsplit("\\", 1)[-1].lower())
    return drin, namen


def lokal(adresse: str) -> bool:
    try:
        return ipaddress.ip_address(adresse.split("%")[0]).is_loopback
    except ValueError:
        return False


def lokaler_name(name: str, rechner: str) -> bool:
    n, r = name.rstrip(".").lower(), rechner.lower()
    return n in ("localhost", r, f"{r}.local") or n == "1.0.0.127.in-addr.arpa"


def auswerten(netz: list[dict], dns: list[dict], pids: set[int], marke: str, rechner: str) -> dict:
    """Zählt, was aus dem Paket kommt: Kennung im Prozessbaum oder Programm im Paketordner (`marke`: Pfad ohne Laufwerk)."""
    marke = marke.lower()
    r = {"oertlich": 0, "nach_aussen": [], "lauscht_oertlich": 0, "lauscht_offen": [], "namen_oertlich": 0, "namen_nach_aussen": []}
    for e in netz:
        d = e["daten"]
        programm = d.get("application", "").lower()
        if int(d.get("processid") or 0) not in pids and marke not in programm:
            continue
        kurz = programm.rsplit("\\", 1)[-1]
        if e["id"] == 5154:  # ein Programm beginnt zu lauschen
            if lokal(d.get("sourceaddress", "")):
                r["lauscht_oertlich"] += 1
            else:
                r["lauscht_offen"].append(f"{kurz} {d.get('sourceaddress')}:{d.get('sourceport')}")
        elif lokal(d.get("sourceaddress", "")) and lokal(d.get("destaddress", "")):
            r["oertlich"] += 1
        else:
            r["nach_aussen"].append(f"{kurz} {d.get('sourceaddress')}:{d.get('sourceport')} -> {d.get('destaddress')}:{d.get('destport')}" + (" (gesperrt)" if e["id"] == 5157 else ""))
    for e in dns:
        if e["pid"] not in pids:
            continue
        name = e["daten"].get("queryname", "")
        if lokaler_name(name, rechner):
            r["namen_oertlich"] += 1
        else:
            r["namen_nach_aussen"].append(name)
    return r


def gegenprobe_fehlt(r: dict) -> list[str]:
    """Was die Gegenprobe hätte zeigen müssen und nicht zeigt. Leer: Das Verfahren sieht Verbindungen und Namensabfragen."""
    fehlt = [f"Verbindung zu {a}" for a in (PROBE_TCP, PROBE_UDP) if not any(f"-> {a}:" in z for z in r["nach_aussen"])]
    return fehlt + ([] if PROBE_NAME in [n.rstrip(".") for n in r["namen_nach_aussen"]] else [f"Namensabfrage {PROBE_NAME}"])


def bestanden(r: dict, schritte: list[dict], programme: set[str]) -> list[str]:
    """Die Gründe, aus denen der Nachweis nicht gilt; leer heißt bestanden."""
    gruende = []
    if r["nach_aussen"]:
        gruende.append(f"{len(r['nach_aussen'])} Verbindungen nach außen")
    if r["namen_nach_aussen"]:
        gruende.append(f"{len(r['namen_nach_aussen'])} Namensabfragen nach außen")
    if r["lauscht_offen"]:
        gruende.append("ein Programm lauscht nicht nur auf diesem Rechner")
    if not r["oertlich"]:
        gruende.append("keine einzige örtliche Verbindung protokolliert: Das Protokoll ist unvollständig")
    gruende += [f"Schritt nicht ausgeführt: {s['name']} ({s['stand']})" for s in schritte if not s["ok"]]
    gruende += [f"{p} ist nicht gelaufen" for p in ("llama-server.exe", "tesseract.exe") if p not in programme]
    return gruende


def bericht(doc: dict) -> str:
    r, g = doc["betrieb"], doc["gruende"]
    zeilen = [f"Netznachweis am Windows-Paket, {doc['datum']}", f"Paket: {doc['paket']}   Rechner: {doc['windows']}", "",
              "ERGEBNIS: " + ("BESTANDEN – 0 Verbindungen und 0 Namensabfragen nach außen" if not g else "NICHT BESTANDEN – " + "; ".join(g)), "",
              f"Gegenprobe (absichtlicher Versuch nach außen): {'im Protokoll erkannt' if not doc['gegenprobe_fehlt'] else 'NICHT erkannt: ' + ', '.join(doc['gegenprobe_fehlt'])}",
              f"Beobachtet: {doc['prozesse']} Prozesse ({', '.join(doc['programme'])}), Dauer {doc['dauer_s']} s, davon Leerlauf {doc['nachlauf_s']} s",
              f"Verbindungen nach außen: {len(r['nach_aussen'])}   nur auf diesem Rechner: {r['oertlich']}",
              f"Namensabfragen nach außen: {len(r['namen_nach_aussen'])}   örtliche Namen: {r['namen_oertlich']}",
              f"Lauschende Anschlüsse: {r['lauscht_oertlich']} nur auf diesem Rechner, {len(r['lauscht_offen'])} offen", ""]
    zeilen += [f"  nach außen: {z}" for z in r["nach_aussen"]] + [f"  Name: {n}" for n in r["namen_nach_aussen"]] + [f"  offen: {z}" for z in r["lauscht_offen"]]
    zeilen += ["Ausgeführte Schritte:"] + [f"  {'ok  ' if s['ok'] else 'FEHLT'} {s['name']}: {s['stand']} ({s['sekunden']} s)" for s in doc["schritte"]]
    zeilen += ["", "Nicht erfasst: Browser, Windows selbst, Funktionen außerhalb dieser Schritte. Der Abruf der Modelle liegt vor dem Betrieb und ist nicht Teil der Zählung.", "Ein Messwert ist keine Freigabe."]
    return "\n".join(zeilen) + "\n"


# ---------------------------------------------------------------- Windows
def lauf(*befehl: str) -> str:
    p = subprocess.run(befehl, capture_output=True)
    if p.returncode:
        raise Ungueltig(f"{befehl[0]} {' '.join(befehl[1:3])} ist gescheitert ({p.returncode}): {p.stderr.decode('utf-8', 'replace').strip()}")
    return p.stdout.decode("utf-8", "replace")


def jetzt() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def abfrage(protokoll: str, kennungen: tuple[int, ...], ab: str, bis: str) -> list[dict]:
    wahl = " or ".join(f"EventID={k}" for k in kennungen)
    return ereignisse(lauf("wevtutil", "qe", protokoll, f"/q:*[System[({wahl}) and TimeCreated[@SystemTime>='{ab}' and @SystemTime<='{bis}']]]", "/f:xml"))


def ereignisse_zwischen(ab: str, bis: str) -> tuple[list[dict], list[dict], list[dict]]:
    if abfrage("Security", (1101, 1102), ab, bis):
        raise Ungueltig("Das Sicherheitsprotokoll hat Ereignisse verloren oder wurde geleert.")
    return abfrage("Security", (5154, 5156, 5157), ab, bis), abfrage("Security", (4688,), ab, bis), abfrage(DNS_PROTOKOLL, (3006,), ab, bis)


class Aufzeichnung:
    """Schaltet die Protokolle ein und stellt den vorherigen Stand wieder her."""

    def __init__(self, ablage: Path):
        self.sicherung = ablage / "auditpol-vorher.csv"

    def __enter__(self):
        if os.name != "nt" or not ctypes.windll.shell32.IsUserAnAdmin():
            raise Ungueltig("Der Netznachweis braucht Windows und Administratorrechte.")
        self.sicherung.unlink(missing_ok=True)
        lauf("auditpol", "/backup", f"/file:{self.sicherung}")
        self.dns_war_an = "enabled: true" in lauf("wevtutil", "gl", DNS_PROTOKOLL)
        for unterkategorie in (VERBINDUNGEN, PROZESSE):
            lauf("auditpol", "/set", f"/subcategory:{unterkategorie}", "/success:enable", "/failure:enable")
        lauf("wevtutil", "sl", "Security", "/ms:1073741824")
        lauf("wevtutil", "sl", DNS_PROTOKOLL, "/e:true", "/q:true")
        time.sleep(3)
        return self

    def __exit__(self, *_):
        lauf("auditpol", "/restore", f"/file:{self.sicherung}")
        if not self.dns_war_an:
            lauf("wevtutil", "sl", DNS_PROTOKOLL, "/e:false", "/q:true")
        self.sicherung.unlink(missing_ok=True)


# ---------------------------------------------------------------- Betrieb
def uebernimm_modelle(quelle: Path, ziel: Path) -> list[str]:
    """Die schon geladenen Gewichte samt Prüfvermerk in den eigenen Datenordner: als zweiter Verweis auf dieselbe Datei, sonst als Kopie. Die Daten der Person bleiben unberührt."""
    ziel.mkdir(parents=True, exist_ok=True)
    namen = []
    for datei in [*quelle.glob("*.gguf"), *quelle.glob("*.geprueft")]:
        neu = ziel / datei.name
        if not neu.exists():
            try:
                os.link(datei, neu)
            except OSError:
                shutil.copy2(datei, neu)
        namen.append(datei.name)
    return sorted(namen)


def betreibe(url: str, ordner: Path, unterlagen: Path, schritte: list[dict], sage=print) -> None:
    from vyvy_core import paketmessung as PM
    from vyvy_core import paketstart as PS

    def schritt(name: str, tue) -> None:
        t0 = time.monotonic()
        try:
            ok, stand = tue()
        except (OSError, ValueError, KeyError, PS.Abbruch) as e:
            ok, stand = False, f"{type(e).__name__}: {str(e)[:200]}"
        schritte.append({"name": name, "ok": bool(ok), "stand": str(stand)[:200], "sekunden": round(time.monotonic() - t0, 1)})
        sage(f"  {'ok  ' if ok else 'FEHLT'} {name}: {str(stand)[:120]}")

    PM._docx(unterlagen / "angebot.docx", ["Angebot Nr. AN-2027-101", "Lieferung und Montage von zwölf Regalen", "Die Lieferzeit beträgt drei Wochen ab Auftrag."])
    PM._scan(unterlagen / "rechnung_scan.pdf", ["Nordlicht Elektro GmbH", "Rechnung Nr. RE-2027-204", "Gesamtbetrag inkl. Umsatzsteuer: 4.812,50 EUR", "Zahlbar ohne Abzug bis 17.02.2027"])
    PM._docx(ordner / "mietvertrag.docx", ["Mietvertrag Lagerhalle", PS.PROBE_SATZ])
    kopf: dict[str, str] = {}

    def seite():
        groessen = []
        for pfad in ("/", "/lizenz"):
            with PS._DIREKT.open(url + pfad, timeout=30) as antwort:
                groessen.append(len(antwort.read()))
        kopf["X-Vyvy-Sitzung"] = PS.rufe(url, "/v1/sitzung", {})["sitzung"]
        return all(groessen), f"{groessen[0]} Zeichen"

    def hochladen(name: str):
        anfrage = urllib.request.Request(url + "/v1/hochladen", data=(unterlagen / name).read_bytes(),
                                         headers={**kopf, "Content-Type": "application/octet-stream", "X-Vyvy-Dateiname": urllib.parse.quote(name)})
        with PS._DIREKT.open(anfrage, timeout=PS.FRIST_S) as antwort:
            gespeichert = json.loads(antwort.read())["name"]
        ende = time.monotonic() + PS.FRIST_S
        while (karte := PS.rufe(url, f"/v1/karte/{urllib.parse.quote(gespeichert)}", None, kopf))["status"] == "liest" and time.monotonic() < ende:
            time.sleep(1)
        return karte["status"] != "liest", f"Karte {karte['status']}"

    def auftrag(pfad: str, doc: dict, erwartet: str):
        kennung = PS.rufe(url, pfad, doc, kopf)["auftrag"]
        ende = time.monotonic() + PS.FRIST_S
        while (stand := PS.rufe(url, f"/v1/auftrag/{kennung}", None, kopf))["status"] not in ("fertig", "fehler", "abgebrochen") and time.monotonic() < ende:
            time.sleep(1)
        text = (stand.get("ergebnis") or {}).get("text", "")
        return stand["status"] == "fertig" and erwartet in text, f"{stand['status']}: {text[:150] or stand.get('fehler', '')}"

    def freie_frage():  # eigenes Gespräch: Mit Dateien im Gespräch schreibt die KI nichts frei
        neu = {"X-Vyvy-Sitzung": PS.rufe(url, "/v1/sitzung", {})["sitzung"]}
        a = PS.rufe(url, "/v1/antwort", {"frage": "Wie heißt die Hauptstadt von Frankreich? Antworte in einem Satz."}, neu)
        return "Paris" in a["text"], f"{a['status']}: {a['text'][:100]}"

    def vorschlag():
        a = PS.rufe(url, "/v1/aktion", {"bitte": "Erinnere mich an die Zahlungsfrist der Rechnung.", "dateien": ["rechnung_scan.pdf"]}, kopf)
        return a["status"] in ("vorschlag", "keine", "abgelehnt"), a["status"]

    def verknuepfen():
        PS.rufe(url, "/v1/ordner/verknuepfen", {"pfad": str(ordner), "bestaetigt": True}, kopf)
        PS.rufe(url, "/v1/ordner/freigabe", {"ordner": ".", "bestaetigt": True}, kopf)
        return True, PS.warte_eingelesen(url, kopf, 600.0)["stand"]

    def ordnerfrage():
        a = PS.rufe(url, "/v1/ordner", {"frage": "Welche Kündigungsfrist gilt für die Lagerhalle?"}, kopf)
        return "sieben Monate" in a["text"], f"{a['status']}: {a['text'][:150]}"

    schritt("Seite laden und Gespräch beginnen", seite)
    for name in ("angebot.docx", "rechnung_scan.pdf"):
        schritt(f"{name} hochladen", lambda name=name: hochladen(name))
    schritt("Stellen in der gescannten Rechnung (OCR)", lambda: auftrag("/v1/fundstellen/auftrag", {"frage": "Bis wann ist zu zahlen?", "dateien": ["rechnung_scan.pdf"]}, "17.02.2027"))
    schritt("freie Frage an das Sprachmodell", freie_frage)
    schritt("Aktionsvorschlag", vorschlag)
    schritt("Ordner verknüpfen, freigeben, einlesen", verknuepfen)
    schritt("Frage an den Ordner", ordnerfrage)


def warte_auf_start(prozess: subprocess.Popen, protokoll: Path, sekunden: float) -> str:
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende and prozess.poll() is None:
        for zeile in protokoll.read_text(encoding="utf-8", errors="replace").splitlines():
            if zeile.startswith("Vyvy läuft: "):
                return zeile.removeprefix("Vyvy läuft: ").strip()
        time.sleep(1)
    raise Ungueltig(f"Vyvy ist nicht gestartet:\n{protokoll.read_text(encoding='utf-8', errors='replace')[-2000:]}")


def nachweis(paket: Path, modelle: Path, aus: Path, nachlauf: int, sage=print) -> dict:
    from vyvy_core import paketmessung as PM
    from vyvy_core import paketstart as PS

    paket, aus = paket.resolve(), aus.resolve()
    python = paket / "python" / "python.exe"
    daten, ordner, unterlagen = aus / "daten", aus / "ordner", aus / "unterlagen"
    for o in (daten, ordner, unterlagen):
        shutil.rmtree(o, ignore_errors=True)
        o.mkdir(parents=True)
    vorhanden = uebernimm_modelle(modelle.resolve(), daten / "modell")
    if not {PS.modellangaben()["datei"], PS.einbetter_angaben()["datei"]} <= set(vorhanden):
        raise Ungueltig("Die Modelle liegen noch nicht vor. Erst Vyvy einmal starten und die Downloads bestätigen.")
    marke, rechner = os.path.splitdrive(str(paket))[1] + "\\", platform.node()
    schritte: list[dict] = []
    with Aufzeichnung(aus):
        ab = jetzt()
        probe = int(lauf(str(python), "-B", "-c", GEGENPROBE).split()[-1])
        time.sleep(5)
        netz, _, dns = ereignisse_zwischen(ab, jetzt())
        fehlt = gegenprobe_fehlt(auswerten(netz, dns, {probe}, marke, rechner))
        sage("Gegenprobe: " + ("erkannt" if not fehlt else "NICHT erkannt: " + ", ".join(fehlt)))

        ab, t0 = jetzt(), time.monotonic()
        protokoll = aus / "paketstart.log"
        with protokoll.open("wb") as f:  # ohne --ja: Fehlte ein Modell, scheitert der Start an der Rückfrage, statt still zu laden
            p = subprocess.Popen([str(python), "-B", "-u", "-X", "utf8", "-m", "vyvy_core.paketstart", "--daten", str(daten), "--ohne-browser"],
                                 stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)
        try:
            betreibe(warte_auf_start(p, protokoll, PS.FRIST_S), ordner, unterlagen, schritte, sage)
            sage(f"Leerlauf {nachlauf} s …")
            time.sleep(nachlauf)
        finally:
            p.terminate()  # die Kindprozesse enden mit (Job-Objekte in paketstart)
            p.wait(60)
        dauer = round(time.monotonic() - t0)
        time.sleep(5)
        netz, neue, dns = ereignisse_zwischen(ab, jetzt())
    pids, programme = nachkommen(neue, p.pid)
    betrieb = auswerten(netz, dns, pids, marke, rechner)
    gruende = bestanden(betrieb, schritte, programme) + (["Gegenprobe nicht erkannt: Das Verfahren ist hier blind"] if fehlt else [])
    return {"datum": datetime.now().strftime("%d.%m.%Y %H:%M"), "paket": PM.paketkennung(), "windows": f"{platform.system()} {platform.version()}", "dauer_s": dauer, "nachlauf_s": nachlauf,
            "prozesse": len(pids), "programme": sorted(programme), "gegenprobe_fehlt": fehlt, "betrieb": betrieb, "schritte": schritte, "gruende": gruende}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Netznachweis am Windows-Paket (Administratorrechte nötig)")
    ap.add_argument("--paket", type=Path, required=True, help="der entpackte Paketordner")
    ap.add_argument("--modelle", type=Path, required=True, help="Ordner mit den schon geladenen Modellen (…\\Vyvy\\modell)")
    ap.add_argument("--aus", type=Path, default=Path("netznachweis"))
    ap.add_argument("--nachlauf", type=int, default=120, help="Sekunden Leerlauf nach der letzten Anfrage")
    a = ap.parse_args(argv)
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(errors="replace", line_buffering=True)
    a.aus.mkdir(parents=True, exist_ok=True)
    try:
        doc = nachweis(a.paket, a.modelle, a.aus, a.nachlauf)
    except (Ungueltig, OSError, subprocess.TimeoutExpired) as e:
        print(f"Nachweis ungültig: {e}", file=sys.stderr)
        return 2
    (a.aus / "netznachweis.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    text = bericht(doc)
    (a.aus / "netznachweis.txt").write_text(text, encoding="utf-8-sig")
    print("\n" + text)
    return 2 if doc["gegenprobe_fehlt"] else 1 if doc["gruende"] else 0


if __name__ == "__main__":
    sys.exit(main())
